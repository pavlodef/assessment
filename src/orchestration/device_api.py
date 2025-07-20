from typing import Optional
from dataclasses import dataclass
from enum import Enum


class ConnectionQuality(Enum):
    GOOD = "good"
    FLAKY = "flaky"
    OFFLINE = "offline"


@dataclass
class DeviceInfo:
    device_id: str
    android_version: int
    current_task: Optional[str]
    connection_quality: ConnectionQuality
    last_heartbeat: str


class DeviceStatusAPI:
    """Mock API for device status. In production, would call real API."""

    def __init__(self):
        self.devices = {}

    def get_device_status(self, device_id: str) -> DeviceInfo:
        """Get current device status."""
        if device_id in self.devices:
            return self.devices[device_id]
        raise ValueError(f"Device {device_id} not found")

    def register_device(
        self,
        device_id: str,
        android_version: int,
        current_task: Optional[str] = None,
        connection_quality: ConnectionQuality = ConnectionQuality.GOOD,
        last_heartbeat: str = "2026-03-17T12:00:00Z",
    ):
        """Register a device for testing."""
        self.devices[device_id] = DeviceInfo(
            device_id=device_id,
            android_version=android_version,
            current_task=current_task,
            connection_quality=connection_quality,
            last_heartbeat=last_heartbeat,
        )

    def set_device_idle(self, device_id: str):
        """Mark device as idle."""
        if device_id in self.devices:
            self.devices[device_id].current_task = None

    def set_device_busy(self, device_id: str, task: str):
        """Mark device as busy."""
        if device_id in self.devices:
            self.devices[device_id].current_task = task

    def set_connection_quality(self, device_id: str, quality: ConnectionQuality):
        """Set device connection quality."""
        if device_id in self.devices:
            self.devices[device_id].connection_quality = quality
