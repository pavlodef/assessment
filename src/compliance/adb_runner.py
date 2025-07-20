import asyncio
import re
import json
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)


class ADBCommandRunner:
    """Executes real ADB commands on physical devices."""

    def __init__(self, device_id: str):
        self.device_id = device_id

    async def _run(self, *args: str) -> str:
        """Execute ADB command and return stdout."""
        cmd = ["adb", "-s", self.device_id, *args]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            logger.debug(f"ADB command failed: {' '.join(cmd)}")
            logger.debug(f"stderr: {stderr.decode()}")
            raise RuntimeError(f"ADB command failed: {stderr.decode()}")

        return stdout.decode().strip()

    async def get_property(self, prop: str) -> str:
        """Get system property via getprop."""
        return await self._run("shell", "getprop", prop)

    async def get_setting(self, namespace: str, key: str) -> str:
        """Get setting from Settings provider (system/secure/global)."""
        return await self._run("shell", "settings", "get", namespace, key)

    async def check_locale(self) -> Dict[str, str]:
        """Pull locale/region from multiple sources."""
        return {
            "persist.sys.locale": await self.get_property("persist.sys.locale"),
            "persist.sys.language": await self.get_property("persist.sys.language"),
            "persist.sys.country": await self.get_property("persist.sys.country"),
            "ro.product.locale": await self.get_property("ro.product.locale"),
        }

    async def check_timezone(self) -> Dict[str, str]:
        """Check timezone and auto-timezone settings."""
        return {
            "timezone": await self.get_property("persist.sys.timezone"),
            "auto_time_zone": await self.get_setting("global", "auto_time_zone"),
        }

    async def check_gps(self) -> Dict[str, Any]:
        """Check GPS/location settings and app permissions."""
        location_mode = await self.get_setting("secure", "location_mode")

        packages_output = await self._run("shell", "pm", "list", "packages")
        packages = [
            line.split(":")[1]
            for line in packages_output.split("\n")
            if line.startswith("package:")
        ]

        location_permissions = []
        for pkg in packages:
            try:
                perms = await self._run("shell", "dumpsys", "package", pkg)
                if (
                    "android.permission.ACCESS_BACKGROUND_LOCATION: granted=true"
                    in perms
                ):
                    location_permissions.append(pkg)
            except Exception:
                pass

        return {
            "location_mode": location_mode,
            "apps_with_background_location": location_permissions,
        }

    async def check_wifi(self) -> Dict[str, Any]:
        """Check WiFi state and saved networks."""
        wifi_enabled = await self._run("shell", "settings", "get", "global", "wifi_on")
        
        saved_networks = []
        try:
            wifi_list = await self._run("shell", "cmd", "wifi", "list-networks")
            for line in wifi_list.split("\n"):
                if line and not line.startswith("Network"):
                    saved_networks.append(line.strip())
        except RuntimeError as e:
            if "does not have access to wifi commands" in str(e):
                try:
                    wifi_dump = await self._run("shell", "dumpsys", "wifi")
                    for line in wifi_dump.split("\n"):
                        if "ConfiguredNetworks" in line or "SSID:" in line:
                            if "SSID:" in line:
                                ssid = line.split("SSID:")[1].strip().strip('"')
                                if ssid and ssid not in saved_networks:
                                    saved_networks.append(ssid)
                except Exception:
                    pass
            else:
                raise

        return {
            "wifi_enabled": wifi_enabled,
            "saved_networks": saved_networks,
        }

    async def check_ip_geolocation(self) -> Dict[str, str]:
        """Check device's egress IP from the device itself."""
        try:
            ip_check = await self._run("shell", "curl", "-s", "https://ipinfo.io/json")
            ip_data = json.loads(ip_check)
            return {
                "ip": ip_data.get("ip", ""),
                "country": ip_data.get("country", ""),
                "org": ip_data.get("org", ""),
                "city": ip_data.get("city", ""),
            }
        except Exception as e:
            logger.error(f"IP geolocation check failed: {e}")
            return {"error": str(e)}

    async def check_sim_mcc(self) -> Dict[str, str]:
        """Check SIM state and MCC (handles stale cache trap)."""
        sim_state = await self.get_property("gsm.sim.state")
        mcc = await self.get_property("gsm.sim.operator.numeric")
        telephony_dump = await self._run("shell", "dumpsys", "telephony.registry")

        return {
            "sim_state": sim_state,
            "mcc_from_prop": mcc,
            "telephony_dump_snippet": telephony_dump[:500],
        }

    async def check_device_name(self) -> Dict[str, str]:
        """Check device name from multiple sources."""
        return {
            "net_hostname": await self.get_property("net.hostname"),
            "device_name": await self.get_setting("global", "device_name"),
        }

    async def check_screen_lock(self) -> Dict[str, str]:
        """Check if screen lock is enabled."""
        try:
            locksettings = await self._run("shell", "locksettings", "get-disabled")
            return {"locksettings_disabled": locksettings}
        except Exception:
            lock_pattern = await self.get_setting("system", "lockscreen.disabled")
            return {"lockscreen_disabled": lock_pattern}

    async def check_usb_debugging(self) -> str:
        """Check if USB debugging is enabled."""
        return await self.get_setting("global", "adb_enabled")

    async def check_app_state(self, package_name: str) -> Dict[str, Any]:
        """Check if app is installed, version, and leftover data."""
        try:
            package_dump = await self._run("shell", "dumpsys", "package", package_name)

            version_match = re.search(r"versionName=([^\s]+)", package_dump)
            version = version_match.group(1) if version_match else "unknown"

            data_dir = f"/data/data/{package_name}"
            data_check = await self._run("shell", "ls", data_dir)

            return {
                "installed": True,
                "version": version,
                "has_data": bool(data_check),
                "data_preview": data_check[:200],
            }
        except RuntimeError:
            return {
                "installed": False,
                "version": None,
                "has_data": False,
            }
