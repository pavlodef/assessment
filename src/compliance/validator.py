import re
from typing import List
from dataclasses import dataclass, field
from enum import Enum
import logging

from .adb_runner import ADBCommandRunner

logger = logging.getLogger(__name__)


class CheckStatus(Enum):
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"


@dataclass
class ComplianceCheck:
    name: str
    status: CheckStatus
    message: str
    raw_output: str | None = None


@dataclass
class ComplianceResult:
    device_id: str
    pass_overall: bool
    checks: List[ComplianceCheck] = field(default_factory=list)

    @property
    def failures(self) -> List[ComplianceCheck]:
        return [c for c in self.checks if c.status == CheckStatus.FAIL]

    @property
    def warnings(self) -> List[ComplianceCheck]:
        return [c for c in self.checks if c.status == CheckStatus.WARN]


class DeviceComplianceValidator:
    """Evaluates device compliance based on ADB command results."""

    AUTOMATION_PATTERNS = [
        r"device[-_]?\d+",
        r"bot[-_]?\d+",
        r"test[-_]?\d+",
        r"automation",
        r"farm",
    ]

    DATACENTER_ASN_PATTERNS = [
        "amazon",
        "google cloud",
        "azure",
        "digitalocean",
        "linode",
        "vultr",
        "ovh",
        "hetzner",
    ]

    def __init__(
        self, device_id: str, target_package: str = "com.zhiliaoapp.musically"
    ):
        self.device_id = device_id
        self.target_package = target_package
        self.runner = ADBCommandRunner(device_id)

    async def validate(self) -> ComplianceResult:
        """Run all compliance checks and return structured result."""
        result = ComplianceResult(device_id=self.device_id, pass_overall=True)

        checks = [
            self._check_locale(),
            self._check_timezone(),
            self._check_gps(),
            self._check_wifi(),
            self._check_ip(),
            self._check_sim_mcc(),
            self._check_device_name(),
            self._check_screen_lock(),
            self._check_usb_debugging(),
            self._check_app_state(),
        ]

        for check_coro in checks:
            check = await check_coro
            result.checks.append(check)
            if check.status == CheckStatus.FAIL:
                result.pass_overall = False

        return result

    async def _check_locale(self) -> ComplianceCheck:
        """Verify locale is US English."""
        locale_data = await self.runner.check_locale()

        us_indicators = ["en_US", "en-US", "US", "en"]
        locale_values = list(locale_data.values())

        us_count = sum(
            1 for val in locale_values if any(ind in val for ind in us_indicators)
        )

        if us_count == 0:
            return ComplianceCheck(
                name="Locale",
                status=CheckStatus.FAIL,
                message=f"No US locale found in any property: {locale_data}",
                raw_output=str(locale_data),
            )
        elif us_count < len([v for v in locale_values if v]):
            return ComplianceCheck(
                name="Locale",
                status=CheckStatus.WARN,
                message=f"Locale properties disagree: {locale_data}",
                raw_output=str(locale_data),
            )
        else:
            return ComplianceCheck(
                name="Locale",
                status=CheckStatus.PASS,
                message="All locale properties set to US",
                raw_output=str(locale_data),
            )

    async def _check_timezone(self) -> ComplianceCheck:
        """Verify timezone is set and auto-timezone is disabled."""
        tz_data = await self.runner.check_timezone()

        timezone = tz_data.get("timezone", "")
        auto_tz = tz_data.get("auto_time_zone", "")

        if not timezone:
            return ComplianceCheck(
                name="Timezone",
                status=CheckStatus.FAIL,
                message="Timezone not set",
                raw_output=str(tz_data),
            )

        if auto_tz == "1":
            return ComplianceCheck(
                name="Timezone",
                status=CheckStatus.FAIL,
                message="Auto-timezone is enabled (should be disabled)",
                raw_output=str(tz_data),
            )

        return ComplianceCheck(
            name="Timezone",
            status=CheckStatus.PASS,
            message=f"Timezone: {timezone}, auto-timezone disabled",
            raw_output=str(tz_data),
        )

    async def _check_gps(self) -> ComplianceCheck:
        """Verify GPS is off and no apps have background location permission."""
        gps_data = await self.runner.check_gps()

        location_mode = gps_data.get("location_mode", "")
        bg_location_apps = gps_data.get("apps_with_background_location", [])

        if location_mode != "0":
            return ComplianceCheck(
                name="GPS",
                status=CheckStatus.FAIL,
                message=f"Location mode is {location_mode} (should be 0/off)",
                raw_output=str(gps_data),
            )

        if bg_location_apps:
            return ComplianceCheck(
                name="GPS",
                status=CheckStatus.FAIL,
                message=f"Apps with background location permission: {bg_location_apps}",
                raw_output=str(gps_data),
            )

        return ComplianceCheck(
            name="GPS",
            status=CheckStatus.PASS,
            message="Location off, no apps with background location permission",
            raw_output=str(gps_data),
        )

    async def _check_wifi(self) -> ComplianceCheck:
        """Verify WiFi state and no saved networks."""
        wifi_data = await self.runner.check_wifi()

        saved_networks = wifi_data.get("saved_networks", [])

        if saved_networks:
            return ComplianceCheck(
                name="WiFi",
                status=CheckStatus.FAIL,
                message=f"Found {len(saved_networks)} saved WiFi networks (should be 0)",
                raw_output=str(wifi_data),
            )

        return ComplianceCheck(
            name="WiFi",
            status=CheckStatus.PASS,
            message="No saved WiFi networks",
            raw_output=str(wifi_data),
        )

    async def _check_ip(self) -> ComplianceCheck:
        """Verify device IP is US-based and not from a datacenter."""
        ip_data = await self.runner.check_ip_geolocation()

        if "error" in ip_data:
            return ComplianceCheck(
                name="IP Geolocation",
                status=CheckStatus.WARN,
                message=f"Could not verify IP: {ip_data['error']}",
                raw_output=str(ip_data),
            )

        country = ip_data.get("country", "")
        org = ip_data.get("org", "").lower()

        if country != "US":
            return ComplianceCheck(
                name="IP Geolocation",
                status=CheckStatus.FAIL,
                message=f"IP is not US-based: {country}",
                raw_output=str(ip_data),
            )

        for pattern in self.DATACENTER_ASN_PATTERNS:
            if pattern in org:
                return ComplianceCheck(
                    name="IP Geolocation",
                    status=CheckStatus.FAIL,
                    message=f"IP appears to be from datacenter: {org}",
                    raw_output=str(ip_data),
                )

        return ComplianceCheck(
            name="IP Geolocation",
            status=CheckStatus.PASS,
            message=f"US-based residential IP: {ip_data.get('city', 'unknown')}",
            raw_output=str(ip_data),
        )

    async def _check_sim_mcc(self) -> ComplianceCheck:
        """Verify SIM state before trusting MCC (stale cache trap)."""
        sim_data = await self.runner.check_sim_mcc()

        sim_state = sim_data.get("sim_state", "")
        mcc = sim_data.get("mcc_from_prop", "")

        if sim_state in ["ABSENT", "NOT_READY", ""]:
            if mcc and mcc != "":
                return ComplianceCheck(
                    name="SIM/MCC",
                    status=CheckStatus.WARN,
                    message=f"SIM state is {sim_state} but MCC shows {mcc} (stale cache)",
                    raw_output=str(sim_data),
                )
            return ComplianceCheck(
                name="SIM/MCC",
                status=CheckStatus.PASS,
                message=f"No SIM inserted (state: {sim_state})",
                raw_output=str(sim_data),
            )

        if (
            not mcc
            or not mcc.startswith("310")
            and not mcc.startswith("311")
            and not mcc.startswith("312")
        ):
            return ComplianceCheck(
                name="SIM/MCC",
                status=CheckStatus.FAIL,
                message=f"SIM MCC is {mcc} (should be 310/311/312 for US)",
                raw_output=str(sim_data),
            )

        return ComplianceCheck(
            name="SIM/MCC",
            status=CheckStatus.PASS,
            message=f"US SIM detected: MCC {mcc}",
            raw_output=str(sim_data),
        )

    async def _check_device_name(self) -> ComplianceCheck:
        """Check device name for automation-revealing patterns."""
        name_data = await self.runner.check_device_name()

        names = [name_data.get("net_hostname", ""), name_data.get("device_name", "")]

        for name in names:
            if not name:
                continue
            for pattern in self.AUTOMATION_PATTERNS:
                if re.search(pattern, name.lower()):
                    return ComplianceCheck(
                        name="Device Name",
                        status=CheckStatus.FAIL,
                        message=f"Device name reveals automation pattern: {name}",
                        raw_output=str(name_data),
                    )

        return ComplianceCheck(
            name="Device Name",
            status=CheckStatus.PASS,
            message=f"Device names look normal: {names}",
            raw_output=str(name_data),
        )

    async def _check_screen_lock(self) -> ComplianceCheck:
        """Verify screen lock is disabled for automation."""
        lock_data = await self.runner.check_screen_lock()

        disabled = lock_data.get("locksettings_disabled") == "true" or lock_data.get(
            "lockscreen_disabled"
        ) == "1"

        if not disabled:
            return ComplianceCheck(
                name="Screen Lock",
                status=CheckStatus.FAIL,
                message="Screen lock is enabled (should be disabled for automation)",
                raw_output=str(lock_data),
            )

        return ComplianceCheck(
            name="Screen Lock",
            status=CheckStatus.PASS,
            message="Screen lock disabled",
            raw_output=str(lock_data),
        )

    async def _check_usb_debugging(self) -> ComplianceCheck:
        """Verify USB debugging is enabled (required for ADB)."""
        adb_enabled = await self.runner.check_usb_debugging()

        if adb_enabled != "1":
            return ComplianceCheck(
                name="USB Debugging",
                status=CheckStatus.FAIL,
                message="USB debugging is not enabled",
                raw_output=adb_enabled,
            )

        return ComplianceCheck(
            name="USB Debugging",
            status=CheckStatus.PASS,
            message="USB debugging enabled",
            raw_output=adb_enabled,
        )

    async def _check_app_state(self) -> ComplianceCheck:
        """Verify target app is installed and check for leftover data."""
        app_data = await self.runner.check_app_state(self.target_package)

        if not app_data.get("installed"):
            return ComplianceCheck(
                name="App State",
                status=CheckStatus.FAIL,
                message=f"Target app {self.target_package} is not installed",
                raw_output=str(app_data),
            )

        version = app_data.get("version", "unknown")
        has_data = app_data.get("has_data", False)

        if not has_data:
            return ComplianceCheck(
                name="App State",
                status=CheckStatus.WARN,
                message=f"App {self.target_package} v{version} installed but no data found",
                raw_output=str(app_data),
            )

        return ComplianceCheck(
            name="App State",
            status=CheckStatus.PASS,
            message=f"App {self.target_package} v{version} installed with data",
            raw_output=str(app_data),
        )
