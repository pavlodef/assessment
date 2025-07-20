import pytest
from unittest.mock import AsyncMock, patch
from src.compliance.adb_runner import ADBCommandRunner
from src.compliance.validator import (
    DeviceComplianceValidator,
    CheckStatus,
    ComplianceResult,
)


@pytest.fixture
def mock_runner():
    """Mock ADB command runner."""
    runner = AsyncMock(spec=ADBCommandRunner)
    runner.device_id = "TEST_DEVICE_123"
    return runner


class TestADBCommandRunner:
    """Tests for ADB command execution."""
    
    @pytest.mark.asyncio
    async def test_get_property_success(self):
        """Test successful property retrieval."""
        runner = ADBCommandRunner("DEVICE_001")
        
        with patch("asyncio.create_subprocess_exec") as mock_exec:
            mock_proc = AsyncMock()
            mock_proc.communicate.return_value = (b"America/New_York\n", b"")
            mock_proc.returncode = 0
            mock_exec.return_value = mock_proc
            
            result = await runner.get_property("persist.sys.timezone")
            assert result == "America/New_York"
    
    @pytest.mark.asyncio
    async def test_get_property_failure(self):
        """Test property retrieval failure handling."""
        runner = ADBCommandRunner("DEVICE_001")
        
        with patch("asyncio.create_subprocess_exec") as mock_exec:
            mock_proc = AsyncMock()
            mock_proc.communicate.return_value = (b"", b"error: device not found\n")
            mock_proc.returncode = 1
            mock_exec.return_value = mock_proc
            
            with pytest.raises(RuntimeError, match="ADB command failed"):
                await runner.get_property("persist.sys.timezone")


class TestLocaleCheck:
    """Tests for locale validation."""
    
    @pytest.mark.asyncio
    async def test_locale_all_us(self, mock_runner):
        """Test device with all US locale properties."""
        mock_runner.check_locale.return_value = {
            "persist.sys.locale": "en-US",
            "persist.sys.language": "en",
            "persist.sys.country": "US",
            "ro.product.locale": "en-US",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_locale()
        assert check.status == CheckStatus.PASS
    
    @pytest.mark.asyncio
    async def test_locale_properties_disagree(self, mock_runner):
        """Test device where locale properties disagree (WARNING)."""
        mock_runner.check_locale.return_value = {
            "persist.sys.locale": "en-US",
            "persist.sys.language": "en",
            "persist.sys.country": "GB",
            "ro.product.locale": "en-US",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_locale()
        assert check.status == CheckStatus.WARN
        assert "disagree" in check.message
    
    @pytest.mark.asyncio
    async def test_locale_no_us(self, mock_runner):
        """Test device with no US locale properties (FAIL)."""
        mock_runner.check_locale.return_value = {
            "persist.sys.locale": "zh-CN",
            "persist.sys.language": "zh",
            "persist.sys.country": "CN",
            "ro.product.locale": "zh-CN",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_locale()
        assert check.status == CheckStatus.FAIL


class TestTimezoneCheck:
    """Tests for timezone validation."""
    
    @pytest.mark.asyncio
    async def test_timezone_valid(self, mock_runner):
        """Test valid timezone with auto-timezone disabled."""
        mock_runner.check_timezone.return_value = {
            "timezone": "America/New_York",
            "auto_time_zone": "0",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_timezone()
        assert check.status == CheckStatus.PASS
    
    @pytest.mark.asyncio
    async def test_timezone_auto_enabled(self, mock_runner):
        """Test timezone with auto-timezone enabled (FAIL)."""
        mock_runner.check_timezone.return_value = {
            "timezone": "America/New_York",
            "auto_time_zone": "1",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_timezone()
        assert check.status == CheckStatus.FAIL
        assert "Auto-timezone is enabled" in check.message


class TestGPSCheck:
    """Tests for GPS/location validation."""
    
    @pytest.mark.asyncio
    async def test_gps_off_no_permissions(self, mock_runner):
        """Test GPS off with no background location permissions."""
        mock_runner.check_gps.return_value = {
            "location_mode": "0",
            "apps_with_background_location": [],
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_gps()
        assert check.status == CheckStatus.PASS
    
    @pytest.mark.asyncio
    async def test_gps_off_but_app_has_permission(self, mock_runner):
        """Test location mode off but app holds background location permission (FAIL)."""
        mock_runner.check_gps.return_value = {
            "location_mode": "0",
            "apps_with_background_location": ["com.google.maps", "com.uber.app"],
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_gps()
        assert check.status == CheckStatus.FAIL
        assert "google.maps" in check.message


class TestWiFiCheck:
    """Tests for WiFi validation."""
    
    @pytest.mark.asyncio
    async def test_wifi_no_saved_networks(self, mock_runner):
        """Test device with no saved WiFi networks."""
        mock_runner.check_wifi.return_value = {
            "wifi_enabled": "1",
            "saved_networks": [],
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_wifi()
        assert check.status == CheckStatus.PASS
    
    @pytest.mark.asyncio
    async def test_wifi_with_saved_networks(self, mock_runner):
        """Test device with saved WiFi networks (FAIL)."""
        mock_runner.check_wifi.return_value = {
            "wifi_enabled": "1",
            "saved_networks": ["HomeNetwork", "CoffeeShop_Free"],
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_wifi()
        assert check.status == CheckStatus.FAIL
        assert "2 saved WiFi networks" in check.message
    
    @pytest.mark.asyncio
    async def test_wifi_hidden_saved_network(self, mock_runner):
        """Test device with hidden saved network."""
        mock_runner.check_wifi.return_value = {
            "wifi_enabled": "1",
            "saved_networks": ["<hidden_network>"],
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_wifi()
        assert check.status == CheckStatus.FAIL


class TestSIMMCCCheck:
    """Tests for SIM/MCC validation - THE TRAP."""
    
    @pytest.mark.asyncio
    async def test_sim_absent_no_mcc(self, mock_runner):
        """Test SIM absent with no stale MCC."""
        mock_runner.check_sim_mcc.return_value = {
            "sim_state": "ABSENT",
            "mcc_from_prop": "",
            "telephony_dump_snippet": "No SIM detected",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_sim_mcc()
        assert check.status == CheckStatus.PASS
        assert "No SIM inserted" in check.message
    
    @pytest.mark.asyncio
    async def test_sim_absent_stale_mcc_trap(self, mock_runner):
        """Test THE TRAP: SIM absent but stale MCC cached (WARNING)."""
        mock_runner.check_sim_mcc.return_value = {
            "sim_state": "ABSENT",
            "mcc_from_prop": "45201",
            "telephony_dump_snippet": "Last known MCC: 45201",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_sim_mcc()
        assert check.status == CheckStatus.WARN
        assert "stale cache" in check.message
        assert "45201" in check.message
    
    @pytest.mark.asyncio
    async def test_sim_present_us_mcc(self, mock_runner):
        """Test SIM present with valid US MCC."""
        mock_runner.check_sim_mcc.return_value = {
            "sim_state": "READY",
            "mcc_from_prop": "310260",
            "telephony_dump_snippet": "MCC: 310",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_sim_mcc()
        assert check.status == CheckStatus.PASS
        assert "US SIM detected" in check.message
    
    @pytest.mark.asyncio
    async def test_sim_present_foreign_mcc(self, mock_runner):
        """Test SIM present with foreign MCC (FAIL)."""
        mock_runner.check_sim_mcc.return_value = {
            "sim_state": "READY",
            "mcc_from_prop": "45201",
            "telephony_dump_snippet": "MCC: 452",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_sim_mcc()
        assert check.status == CheckStatus.FAIL
        assert "45201" in check.message


class TestIPGeolocationCheck:
    """Tests for IP geolocation validation."""
    
    @pytest.mark.asyncio
    async def test_ip_us_residential(self, mock_runner):
        """Test US-based residential IP."""
        mock_runner.check_ip_geolocation.return_value = {
            "ip": "73.45.123.89",
            "country": "US",
            "org": "AS7922 Comcast Cable Communications",
            "city": "Philadelphia",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_ip()
        assert check.status == CheckStatus.PASS
        assert "residential" in check.message
    
    @pytest.mark.asyncio
    async def test_ip_us_datacenter(self, mock_runner):
        """Test US IP but from datacenter (FAIL)."""
        mock_runner.check_ip_geolocation.return_value = {
            "ip": "54.123.45.67",
            "country": "US",
            "org": "AS14618 Amazon.com, Inc.",
            "city": "Ashburn",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_ip()
        assert check.status == CheckStatus.FAIL
        assert "datacenter" in check.message
    
    @pytest.mark.asyncio
    async def test_ip_non_us(self, mock_runner):
        """Test non-US IP (FAIL)."""
        mock_runner.check_ip_geolocation.return_value = {
            "ip": "185.45.123.89",
            "country": "DE",
            "org": "AS3320 Deutsche Telekom AG",
            "city": "Berlin",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_ip()
        assert check.status == CheckStatus.FAIL
        assert "not US-based" in check.message


class TestDeviceNameCheck:
    """Tests for device name validation."""
    
    @pytest.mark.asyncio
    async def test_device_name_normal(self, mock_runner):
        """Test normal device name."""
        mock_runner.check_device_name.return_value = {
            "net_hostname": "android-abc123def456",
            "device_name": "John's Phone",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_device_name()
        assert check.status == CheckStatus.PASS
    
    @pytest.mark.asyncio
    async def test_device_name_automation_pattern(self, mock_runner):
        """Test device name revealing automation pattern (FAIL)."""
        mock_runner.check_device_name.return_value = {
            "net_hostname": "device-042",
            "device_name": "automation_phone_12",
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        check = await validator._check_device_name()
        assert check.status == CheckStatus.FAIL
        assert "automation pattern" in check.message


class TestFullComplianceValidation:
    """Integration tests for full compliance validation."""
    
    @pytest.mark.asyncio
    async def test_fully_compliant_device(self, mock_runner):
        """Test device passing all checks."""
        mock_runner.check_locale.return_value = {
            "persist.sys.locale": "en-US",
            "persist.sys.language": "en",
            "persist.sys.country": "US",
            "ro.product.locale": "en-US",
        }
        mock_runner.check_timezone.return_value = {
            "timezone": "America/New_York",
            "auto_time_zone": "0",
        }
        mock_runner.check_gps.return_value = {
            "location_mode": "0",
            "apps_with_background_location": [],
        }
        mock_runner.check_wifi.return_value = {
            "wifi_enabled": "1",
            "saved_networks": [],
        }
        mock_runner.check_ip_geolocation.return_value = {
            "ip": "73.45.123.89",
            "country": "US",
            "org": "AS7922 Comcast Cable",
            "city": "Philadelphia",
        }
        mock_runner.check_sim_mcc.return_value = {
            "sim_state": "ABSENT",
            "mcc_from_prop": "",
            "telephony_dump_snippet": "No SIM",
        }
        mock_runner.check_device_name.return_value = {
            "net_hostname": "android-abc123",
            "device_name": "My Phone",
        }
        mock_runner.check_screen_lock.return_value = {
            "locksettings_disabled": "true",
        }
        mock_runner.check_usb_debugging.return_value = "1"
        mock_runner.check_app_state.return_value = {
            "installed": True,
            "version": "27.5.4",
            "has_data": True,
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        result = await validator.validate()
        
        assert result.pass_overall is True
        assert len(result.failures) == 0
        assert len(result.checks) == 10
    
    @pytest.mark.asyncio
    async def test_device_with_multiple_failures(self, mock_runner):
        """Test device failing multiple checks."""
        mock_runner.check_locale.return_value = {
            "persist.sys.locale": "en-US",
            "persist.sys.language": "en",
            "persist.sys.country": "US",
            "ro.product.locale": "en-US",
        }
        mock_runner.check_timezone.return_value = {
            "timezone": "America/New_York",
            "auto_time_zone": "1",
        }
        mock_runner.check_gps.return_value = {
            "location_mode": "3",
            "apps_with_background_location": ["com.google.maps"],
        }
        mock_runner.check_wifi.return_value = {
            "wifi_enabled": "1",
            "saved_networks": ["HomeWiFi"],
        }
        mock_runner.check_ip_geolocation.return_value = {
            "ip": "54.123.45.67",
            "country": "US",
            "org": "AS14618 Amazon.com",
            "city": "Ashburn",
        }
        mock_runner.check_sim_mcc.return_value = {
            "sim_state": "ABSENT",
            "mcc_from_prop": "",
            "telephony_dump_snippet": "No SIM",
        }
        mock_runner.check_device_name.return_value = {
            "net_hostname": "bot-123",
            "device_name": "automation",
        }
        mock_runner.check_screen_lock.return_value = {
            "locksettings_disabled": "true",
        }
        mock_runner.check_usb_debugging.return_value = "1"
        mock_runner.check_app_state.return_value = {
            "installed": True,
            "version": "27.5.4",
            "has_data": True,
        }
        
        validator = DeviceComplianceValidator("DEVICE_001")
        validator.runner = mock_runner
        
        result = await validator.validate()
        
        assert result.pass_overall is False
        assert len(result.failures) >= 5
        failure_names = [f.name for f in result.failures]
        assert "Timezone" in failure_names
        assert "GPS" in failure_names
        assert "WiFi" in failure_names
        assert "IP Geolocation" in failure_names
        assert "Device Name" in failure_names
