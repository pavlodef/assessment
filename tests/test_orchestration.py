import pytest
from unittest.mock import AsyncMock
from src.orchestration.orchestrator import (
    FleetOrchestrator,
    DeviceStatus,
    RolloutStatus,
)
from src.orchestration.device_api import DeviceStatusAPI, ConnectionQuality


@pytest.fixture
def device_api():
    """Device status API with test devices."""
    api = DeviceStatusAPI()

    for version in [8, 9, 10, 11]:
        for i in range(10):
            device_id = f"device_v{version}_{i}"
            api.register_device(
                device_id=device_id,
                android_version=version,
                current_task=None,
                connection_quality=ConnectionQuality.GOOD,
            )

    return api


@pytest.fixture
def config_script():
    """Mock configuration script."""
    return AsyncMock()


@pytest.fixture
def compliance_validator():
    """Mock compliance validator that always passes."""

    async def validator(device_id):
        return {"pass_overall": True, "failures": []}

    return validator


class TestWavePlanning:
    @pytest.mark.asyncio
    async def test_wave_1_selects_one_device_per_version(
        self, device_api, config_script
    ):
        """Wave 1 should select one device per Android version (4 total for versions 8-11)."""
        orchestrator = FleetOrchestrator(device_api, config_script)

        device_ids = [f"device_v{v}_{i}" for v in [8, 9, 10, 11] for i in range(10)]
        waves = orchestrator._plan_waves(device_ids)

        assert len(waves) >= 1
        assert len(waves[0]) == 4

        versions = []
        for device_id in waves[0]:
            info = device_api.get_device_status(device_id)
            versions.append(info.android_version)

        assert sorted(set(versions)) == [8, 9, 10, 11]

    @pytest.mark.asyncio
    async def test_wave_2_has_20_devices(self, device_api, config_script):
        """Wave 2 should have 20 devices."""
        orchestrator = FleetOrchestrator(device_api, config_script)

        device_ids = [f"device_v{v}_{i}" for v in [8, 9, 10, 11] for i in range(10)]
        waves = orchestrator._plan_waves(device_ids)

        if len(waves) >= 2:
            assert len(waves[1]) == 20

    @pytest.mark.asyncio
    async def test_skips_busy_devices(self, device_api, config_script):
        """Should skip devices that are currently busy."""
        device_api.set_device_busy("device_v8_0", "running_campaign")

        orchestrator = FleetOrchestrator(device_api, config_script)
        device_ids = [f"device_v{v}_{i}" for v in [8, 9, 10, 11] for i in range(10)]
        waves = orchestrator._plan_waves(device_ids)

        all_wave_devices = [d for wave in waves for d in wave]
        assert "device_v8_0" not in all_wave_devices

    @pytest.mark.asyncio
    async def test_skips_offline_devices(self, device_api, config_script):
        """Should skip offline devices."""
        device_api.set_connection_quality("device_v9_0", ConnectionQuality.OFFLINE)

        orchestrator = FleetOrchestrator(device_api, config_script)
        device_ids = [f"device_v{v}_{i}" for v in [8, 9, 10, 11] for i in range(10)]
        waves = orchestrator._plan_waves(device_ids)

        all_wave_devices = [d for wave in waves for d in wave]
        assert "device_v9_0" not in all_wave_devices


class TestWaveExecution:
    @pytest.mark.asyncio
    async def test_wave_1_halt_on_single_failure(
        self, device_api, compliance_validator
    ):
        """Wave 1 should halt entire rollout if any device fails."""

        async def failing_script(device_id):
            if device_id == "device_v8_0":
                raise ValueError("Configuration failed")

        orchestrator = FleetOrchestrator(
            device_api, failing_script, compliance_validator
        )

        device_ids = [
            "device_v8_0",
            "device_v9_0",
            "device_v10_0",
            "device_v11_0",
            "device_v8_1",
        ]
        status = await orchestrator.rollout(device_ids)

        assert status.halted is True
        assert status.waves_completed == 0

    @pytest.mark.asyncio
    async def test_wave_2_continues_on_single_failure(
        self, device_api, compliance_validator
    ):
        """Wave 2+ should continue if failure rate < 2%."""
        call_count = {"count": 0}

        async def occasional_failure(device_id):
            call_count["count"] += 1
            if call_count["count"] == 15:
                raise ValueError("Random failure")

        orchestrator = FleetOrchestrator(
            device_api, occasional_failure, compliance_validator
        )

        device_ids = [f"device_v{v}_{i}" for v in [8, 9, 10, 11] for i in range(6)]
        status = await orchestrator.rollout(device_ids)

        assert status.halted is False
        assert status.succeeded > 0

    @pytest.mark.asyncio
    async def test_connection_drop_marks_interrupted_not_failed(
        self, device_api, compliance_validator
    ):
        """Connection drops should mark device as interrupted, not failed."""

        async def connection_drop_script(device_id):
            if device_id == "device_v8_0":
                raise ConnectionError("Connection lost")

        orchestrator = FleetOrchestrator(
            device_api, connection_drop_script, compliance_validator
        )

        result = await orchestrator._update_device("device_v8_0")

        assert result.status == DeviceStatus.INTERRUPTED
        assert "Connection failed" in result.error

    @pytest.mark.asyncio
    async def test_connection_retry_three_times(self, device_api, compliance_validator):
        """Should retry connection 3 times before marking interrupted."""
        attempt_count = {"count": 0}

        async def intermittent_connection(device_id):
            attempt_count["count"] += 1
            if attempt_count["count"] < 3:
                raise ConnectionError(f"Attempt {attempt_count['count']} failed")

        orchestrator = FleetOrchestrator(
            device_api, intermittent_connection, compliance_validator
        )

        result = await orchestrator._update_device("device_v8_0")

        assert result.status == DeviceStatus.SUCCEEDED
        assert attempt_count["count"] == 3


class TestRollback:
    @pytest.mark.asyncio
    async def test_rollback_on_high_failure_rate(
        self, device_api, compliance_validator
    ):
        """Should rollback wave if failure rate exceeds 2%."""
        call_count = {"count": 0}

        async def high_failure_script(device_id):
            call_count["count"] += 1
            if call_count["count"] <= 2:
                raise ValueError("Configuration failed")

        orchestrator = FleetOrchestrator(
            device_api, high_failure_script, compliance_validator
        )

        device_ids = ["device_v8_0", "device_v9_0", "device_v10_0", "device_v11_0"]
        orchestrator.status = RolloutStatus(
            total_devices=len(device_ids), pending=len(device_ids)
        )
        waves = orchestrator._plan_waves(device_ids)

        wave_result = await orchestrator._execute_wave(2, waves[0])

        assert wave_result.failure_rate >= 0.02
        assert wave_result.should_rollback is True

    @pytest.mark.asyncio
    async def test_rollback_restores_snapshot(self, device_api, compliance_validator):
        """Rollback should restore device configuration from snapshot."""
        orchestrator = FleetOrchestrator(device_api, AsyncMock(), compliance_validator)
        orchestrator.status = RolloutStatus(total_devices=2, succeeded=1, failed=1)
        orchestrator._restore_snapshot = AsyncMock()

        from src.orchestration.orchestrator import DeviceResult, WaveResult

        results = [
            DeviceResult(
                device_id="device_v8_0",
                status=DeviceStatus.SUCCEEDED,
                snapshot={"config": "old_data"},
            ),
            DeviceResult(
                device_id="device_v9_0",
                status=DeviceStatus.FAILED,
                snapshot={"config": "old_data"},
            ),
        ]

        wave_result = WaveResult(
            wave_number=2,
            devices=results,
            failure_rate=0.5,
            should_halt=False,
            should_rollback=True,
        )

        await orchestrator._rollback_wave(wave_result)

        assert orchestrator._restore_snapshot.call_count == 2


class TestComplianceValidation:
    @pytest.mark.asyncio
    async def test_post_flight_compliance_failure_marks_device_failed(self, device_api):
        """Device that passes config but fails compliance should be marked as failed."""

        async def passing_script(device_id):
            pass

        async def failing_validator(device_id):
            return {
                "pass_overall": False,
                "failures": [{"name": "GPS", "message": "Location enabled"}],
            }

        orchestrator = FleetOrchestrator(device_api, passing_script, failing_validator)

        result = await orchestrator._update_device("device_v8_0")

        assert result.status == DeviceStatus.FAILED
        assert "compliance failed" in result.error.lower()

    @pytest.mark.asyncio
    async def test_compliance_validation_success(
        self, device_api, compliance_validator
    ):
        """Device that passes both config and compliance should succeed."""
        orchestrator = FleetOrchestrator(device_api, AsyncMock(), compliance_validator)

        result = await orchestrator._update_device("device_v8_0")

        assert result.status == DeviceStatus.SUCCEEDED


class TestStatusDashboard:
    @pytest.mark.asyncio
    async def test_dashboard_shows_realtime_status(
        self, device_api, compliance_validator
    ):
        """Dashboard should show real-time rollout status."""
        orchestrator = FleetOrchestrator(device_api, AsyncMock(), compliance_validator)

        device_ids = [f"device_v{v}_{i}" for v in [8, 9, 10, 11] for i in range(3)]

        rollout_task = orchestrator.rollout(device_ids)

        await rollout_task

        dashboard = orchestrator.get_status_dashboard()

        assert "total_devices" in dashboard
        assert "succeeded" in dashboard
        assert "failed" in dashboard
        assert "interrupted" in dashboard
        assert "rolled_back" in dashboard
        assert dashboard["total_devices"] == len(device_ids)


class TestPreflightChecks:
    @pytest.mark.asyncio
    async def test_preflight_fails_for_busy_device(self, device_api, config_script):
        """Pre-flight should fail for busy devices."""
        device_api.set_device_busy("device_v8_0", "campaign_running")

        orchestrator = FleetOrchestrator(device_api, config_script)

        result = await orchestrator._preflight_check("device_v8_0")

        assert result is False

    @pytest.mark.asyncio
    async def test_preflight_fails_for_offline_device(self, device_api, config_script):
        """Pre-flight should fail for offline devices."""
        device_api.set_connection_quality("device_v8_0", ConnectionQuality.OFFLINE)

        orchestrator = FleetOrchestrator(device_api, config_script)

        result = await orchestrator._preflight_check("device_v8_0")

        assert result is False

    @pytest.mark.asyncio
    async def test_preflight_passes_for_idle_device(self, device_api, config_script):
        """Pre-flight should pass for idle device with good connection."""
        orchestrator = FleetOrchestrator(device_api, config_script)

        result = await orchestrator._preflight_check("device_v8_0")

        assert result is True
