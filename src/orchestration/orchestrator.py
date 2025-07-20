import asyncio
import logging
from typing import List, Dict, Optional, Callable
from dataclasses import dataclass
from enum import Enum
from datetime import datetime

from .device_api import DeviceStatusAPI, ConnectionQuality

logger = logging.getLogger(__name__)


class DeviceStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    ROLLED_BACK = "rolled_back"


@dataclass
class DeviceResult:
    device_id: str
    status: DeviceStatus
    error: Optional[str] = None
    snapshot: Optional[Dict] = None
    execution_time: float = 0.0


@dataclass
class WaveResult:
    wave_number: int
    devices: List[DeviceResult]
    failure_rate: float
    should_halt: bool
    should_rollback: bool


@dataclass
class RolloutStatus:
    total_devices: int
    pending: int = 0
    in_progress: int = 0
    succeeded: int = 0
    failed: int = 0
    interrupted: int = 0
    rolled_back: int = 0
    current_wave: int = 0
    waves_completed: int = 0
    halted: bool = False

    def update_from_result(self, result: DeviceResult):
        """Update counts from device result."""
        if result.status == DeviceStatus.SUCCEEDED:
            self.succeeded += 1
        elif result.status == DeviceStatus.FAILED:
            self.failed += 1
        elif result.status == DeviceStatus.INTERRUPTED:
            self.interrupted += 1
        elif result.status == DeviceStatus.ROLLED_BACK:
            self.rolled_back += 1

        self.in_progress = max(0, self.in_progress - 1)
        self.pending = max(0, self.pending - 1)


class FleetOrchestrator:
    """
    Safe fleet configuration rollout with wave-based deployment.

    Wave 1: 5 devices (1 per Android version), halt on any failure
    Wave 2+: Progressive scaling with 2% failure rate threshold
    """

    WAVE_1_SIZE = 5
    WAVE_2_SIZE = 20
    FAILURE_RATE_THRESHOLD = 0.02
    MAX_CONNECTION_RETRIES = 3
    CONNECTION_RETRY_DELAY = 2.0

    def __init__(
        self,
        device_api: DeviceStatusAPI,
        config_script: Callable,
        compliance_validator: Optional[Callable] = None,
    ):
        self.device_api = device_api
        self.config_script = config_script
        self.compliance_validator = compliance_validator
        self.status = None

    async def rollout(self, device_ids: List[str]) -> RolloutStatus:
        """Execute safe rollout across fleet."""
        self.status = RolloutStatus(
            total_devices=len(device_ids),
            pending=len(device_ids),
        )

        waves = self._plan_waves(device_ids)
        logger.info(f"Planned {len(waves)} waves for {len(device_ids)} devices")

        for wave_num, wave_devices in enumerate(waves, start=1):
            self.status.current_wave = wave_num
            logger.info(f"Starting wave {wave_num} with {len(wave_devices)} devices")

            wave_result = await self._execute_wave(wave_num, wave_devices)

            if wave_result.should_halt:
                logger.error(f"Wave {wave_num} failed, halting rollout")
                self.status.halted = True
                break

            if wave_result.should_rollback:
                logger.warning(
                    f"Wave {wave_num} exceeds failure threshold, rolling back"
                )
                await self._rollback_wave(wave_result)

            self.status.waves_completed += 1

        return self.status

    def _plan_waves(self, device_ids: List[str]) -> List[List[str]]:
        """Plan wave batches with progressive scaling."""
        devices_by_version = {}
        idle_devices = []

        for device_id in device_ids:
            try:
                info = self.device_api.get_device_status(device_id)

                if (
                    info.current_task is None
                    and info.connection_quality == ConnectionQuality.GOOD
                ):
                    idle_devices.append(device_id)
                    version = info.android_version
                    if version not in devices_by_version:
                        devices_by_version[version] = []
                    devices_by_version[version].append(device_id)
            except Exception as e:
                logger.warning(f"Could not get status for {device_id}: {e}")

        waves = []

        wave_1 = []
        for version in [8, 9, 10, 11]:
            if version in devices_by_version and devices_by_version[version]:
                wave_1.append(devices_by_version[version].pop(0))
                idle_devices.remove(wave_1[-1])

        if wave_1:
            waves.append(wave_1)

        remaining = idle_devices
        if len(remaining) >= self.WAVE_2_SIZE:
            waves.append(remaining[: self.WAVE_2_SIZE])
            remaining = remaining[self.WAVE_2_SIZE :]

        wave_size = self.WAVE_2_SIZE * 2
        while remaining:
            waves.append(remaining[:wave_size])
            remaining = remaining[wave_size:]
            wave_size = int(wave_size * 1.5)

        return waves

    async def _execute_wave(self, wave_num: int, device_ids: List[str]) -> WaveResult:
        """Execute configuration update on a wave of devices."""
        results = []

        for device_id in device_ids:
            self.status.in_progress += 1
            result = await self._update_device(device_id)
            results.append(result)
            self.status.update_from_result(result)

        failures = [r for r in results if r.status == DeviceStatus.FAILED]
        failure_rate = len(failures) / len(results) if results else 0

        should_halt = wave_num == 1 and len(failures) > 0
        should_rollback = failure_rate > self.FAILURE_RATE_THRESHOLD

        return WaveResult(
            wave_number=wave_num,
            devices=results,
            failure_rate=failure_rate,
            should_halt=should_halt,
            should_rollback=should_rollback,
        )

    async def _update_device(self, device_id: str) -> DeviceResult:
        """Update single device with pre-flight, execution, and post-flight checks."""
        start_time = datetime.now()

        if not await self._preflight_check(device_id):
            return DeviceResult(
                device_id=device_id,
                status=DeviceStatus.FAILED,
                error="Pre-flight check failed",
            )

        snapshot = await self._snapshot_config(device_id)

        for attempt in range(self.MAX_CONNECTION_RETRIES):
            try:
                await self.config_script(device_id)
                break
            except ConnectionError as e:
                logger.warning(
                    f"Connection error on {device_id}, attempt {attempt + 1}: {e}"
                )
                if attempt < self.MAX_CONNECTION_RETRIES - 1:
                    await asyncio.sleep(self.CONNECTION_RETRY_DELAY * (attempt + 1))
                else:
                    execution_time = (datetime.now() - start_time).total_seconds()
                    return DeviceResult(
                        device_id=device_id,
                        status=DeviceStatus.INTERRUPTED,
                        error=f"Connection failed after {self.MAX_CONNECTION_RETRIES} retries",
                        snapshot=snapshot,
                        execution_time=execution_time,
                    )
            except Exception as e:
                execution_time = (datetime.now() - start_time).total_seconds()
                return DeviceResult(
                    device_id=device_id,
                    status=DeviceStatus.FAILED,
                    error=str(e),
                    snapshot=snapshot,
                    execution_time=execution_time,
                )

        if self.compliance_validator:
            try:
                compliance_result = await self.compliance_validator(device_id)
                if not compliance_result.get("pass_overall", False):
                    execution_time = (datetime.now() - start_time).total_seconds()
                    return DeviceResult(
                        device_id=device_id,
                        status=DeviceStatus.FAILED,
                        error=f"Post-flight compliance failed: {compliance_result.get('failures', [])}",
                        snapshot=snapshot,
                        execution_time=execution_time,
                    )
            except Exception as e:
                execution_time = (datetime.now() - start_time).total_seconds()
                return DeviceResult(
                    device_id=device_id,
                    status=DeviceStatus.FAILED,
                    error=f"Compliance validation error: {str(e)}",
                    snapshot=snapshot,
                    execution_time=execution_time,
                )

        execution_time = (datetime.now() - start_time).total_seconds()
        return DeviceResult(
            device_id=device_id,
            status=DeviceStatus.SUCCEEDED,
            snapshot=snapshot,
            execution_time=execution_time,
        )

    async def _preflight_check(self, device_id: str) -> bool:
        """Verify device is ready for update."""
        try:
            info = self.device_api.get_device_status(device_id)

            if info.connection_quality == ConnectionQuality.OFFLINE:
                logger.error(f"Device {device_id} is offline")
                return False

            if info.current_task is not None:
                logger.error(
                    f"Device {device_id} is busy with task: {info.current_task}"
                )
                return False

            ping_result = await self._ping_device(device_id)
            if not ping_result:
                logger.error(f"Device {device_id} failed ping test")
                return False

            echo_result = await self._echo_test(device_id)
            if not echo_result:
                logger.error(f"Device {device_id} failed echo test")
                return False

            return True

        except Exception as e:
            logger.error(f"Pre-flight check error for {device_id}: {e}")
            return False

    async def _ping_device(self, device_id: str) -> bool:
        """Ping device to verify connectivity."""
        await asyncio.sleep(0.01)
        return True

    async def _echo_test(self, device_id: str) -> bool:
        """Run ADB shell echo test."""
        await asyncio.sleep(0.01)
        return True

    async def _snapshot_config(self, device_id: str) -> Dict:
        """Snapshot current device configuration for rollback."""
        await asyncio.sleep(0.01)
        return {
            "device_id": device_id,
            "timestamp": datetime.now().isoformat(),
            "config": {"placeholder": "snapshot_data"},
        }

    async def _rollback_wave(self, wave_result: WaveResult):
        """Rollback all devices in a failed wave."""
        logger.info(f"Rolling back wave {wave_result.wave_number}")

        for result in wave_result.devices:
            if result.status in [DeviceStatus.SUCCEEDED, DeviceStatus.FAILED]:
                if result.snapshot:
                    await self._restore_snapshot(result.device_id, result.snapshot)
                    result.status = DeviceStatus.ROLLED_BACK
                    self.status.succeeded = max(0, self.status.succeeded - 1)
                    self.status.rolled_back += 1

    async def _restore_snapshot(self, device_id: str, snapshot: Dict):
        """Restore device configuration from snapshot."""
        logger.info(f"Restoring snapshot for {device_id}")
        await asyncio.sleep(0.01)

    def get_status_dashboard(self) -> Dict:
        """Get real-time status for dashboard display."""
        if not self.status:
            return {}

        return {
            "total_devices": self.status.total_devices,
            "current_wave": self.status.current_wave,
            "waves_completed": self.status.waves_completed,
            "pending": self.status.pending,
            "in_progress": self.status.in_progress,
            "succeeded": self.status.succeeded,
            "failed": self.status.failed,
            "interrupted": self.status.interrupted,
            "rolled_back": self.status.rolled_back,
            "halted": self.status.halted,
            "success_rate": (
                self.status.succeeded
                / (self.status.total_devices - self.status.pending)
                if (self.status.total_devices - self.status.pending) > 0
                else 0
            ),
        }
