# Challenge 05: Device Compliance Validator - Technical Explanation

## Real ADB Commands Implementation

### 1. Language/Region Check

**Challenge:** Multiple properties, often disagreeing.

**ADB Commands:**
```bash
adb shell getprop persist.sys.locale      # Returns: en-US
adb shell getprop persist.sys.language    # Returns: en
adb shell getprop persist.sys.country     # Returns: US
adb shell getprop ro.product.locale       # Returns: en-US
```

**Why Multiple Properties:**
- `persist.sys.locale` is the primary locale setting (Android 7+)
- `persist.sys.language` and `persist.sys.country` are legacy (pre-Android 7)
- `ro.product.locale` is the factory default
- They don't always agree, especially on devices that were factory reset or upgraded

**Validation Logic:**
```python
us_indicators = ["en_US", "en-US", "US"]
us_count = sum(1 for val in locale_values if any(ind in val for ind in us_indicators))

if us_count == 0: FAIL
elif us_count < total: WARN (properties disagree)
else: PASS
```

### 2. Timezone Check

**ADB Commands:**
```bash
adb shell getprop persist.sys.timezone              # Returns: America/New_York
adb shell settings get global auto_time_zone        # Returns: 0 or 1
```

**Why Both Checks:**
- `persist.sys.timezone` shows the current timezone
- `auto_time_zone` being enabled (1) means the device will change timezone based on network/GPS
- For automation, we need fixed timezone with auto-timezone disabled

**Settings Provider Key:** `global.auto_time_zone` (not `system` or `secure`)

### 3. GPS/Location Check

**ADB Commands:**
```bash
adb shell settings get secure location_mode         # Returns: 0 (off) or 3 (high accuracy)
adb shell pm list packages                          # Get all packages
adb shell dumpsys package <package_name>            # Check permissions per package
```

**Why Not Just location_mode:**
- A sneaky app can have `ACCESS_BACKGROUND_LOCATION` permission even with location_mode = 0
- The permission persists and can leak location if the setting is toggled back on
- Must iterate all packages and check `android.permission.ACCESS_BACKGROUND_LOCATION: granted=true`

**The Trap:** Checking only Settings.Secure.location_mode misses apps with cached permissions.

### 4. WiFi Check

**ADB Commands:**
```bash
adb shell settings get global wifi_on               # Returns: 0 or 1
adb shell cmd wifi list-networks                    # Lists all saved networks
```

**Why `cmd wifi` Instead of `wpa_cli`:**
- `wpa_cli` requires root on modern Android
- `cmd wifi list-networks` works without root on Android 8+
- Hidden networks still show in this output as `<hidden_network>`

**Validation:** Any saved network (including hidden) fails compliance. Devices should use ethernet or mobile data, not WiFi that could auto-connect to uncontrolled networks.

### 5. IP Geolocation Check

**ADB Commands:**
```bash
adb shell curl -s https://ipinfo.io/json
```

**Why From Device, Not Host:**
- Host machine IP != device IP (device may be on different network/VPN)
- Must verify device's egress IP is US-based and residential
- Datacenter IPs (AWS, GCP, Azure) fail compliance

**Response Parsing:**
```json
{
  "ip": "73.45.123.89",
  "country": "US",
  "org": "AS7922 Comcast Cable Communications",
  "city": "Philadelphia"
}
```

**Validation Logic:**
- `country` must be "US"
- `org` field checked against datacenter ASN patterns (Amazon, Google Cloud, Azure, etc.)
- Alternative API: `https://ipapi.co/json` or `http://ip-api.com/json`

### 6. SIM/MCC Check - THE TRAP

**ADB Commands:**
```bash
adb shell getprop gsm.sim.state                     # Returns: READY, ABSENT, NOT_READY
adb shell getprop gsm.sim.operator.numeric          # Returns: MCC+MNC (e.g., 310260)
adb shell dumpsys telephony.registry                # Full telephony state
```

**THE STALE MCC TRAP:**

When a SIM card is removed, `gsm.sim.state` changes to "ABSENT" immediately. However, `gsm.sim.operator.numeric` **caches the last-seen MCC** and may return a foreign country code (e.g., "45201" for Korea) even with no SIM present.

**Incorrect Approach (Fails the Trap):**
```python
mcc = getprop("gsm.sim.operator.numeric")
if not mcc.startswith("310"):  # US MCC
    FAIL("Foreign SIM")
```

This incorrectly fails devices with no SIM that previously had a foreign SIM inserted.

**Correct Approach:**
```python
sim_state = getprop("gsm.sim.state")
mcc = getprop("gsm.sim.operator.numeric")

if sim_state in ["ABSENT", "NOT_READY", ""]:
    if mcc and mcc != "":
        WARN("SIM absent but stale MCC cached: " + mcc)
    else:
        PASS("No SIM inserted")
elif not mcc.startswith("310"):  # Only check MCC if SIM is present
    FAIL("Foreign SIM: " + mcc)
```

**US MCC Codes:** 310, 311, 312 (different carriers use different prefixes)

### 7. Device Name Check

**ADB Commands:**
```bash
adb shell getprop net.hostname                      # Returns: android-abc123def456
adb shell settings get global device_name           # Returns: "John's Phone"
```

**Why Both:**
- `net.hostname` is the network identifier
- `device_name` is the user-facing name (Settings → About phone)
- Both can reveal automation patterns

**Automation-Revealing Patterns:**
```python
AUTOMATION_PATTERNS = [
    r"device[-_]?\d+",      # device-042, device_12
    r"bot[-_]?\d+",         # bot-7, bot_23
    r"test[-_]?\d+",        # test-5
    r"automation",          # automation_phone
    r"farm",                # phonefarm
]
```

Sequential numbering is the biggest red flag.

### 8. Screen Lock Check

**ADB Commands:**
```bash
adb shell locksettings get-disabled                 # Returns: true or false
adb shell settings get system lockscreen.disabled   # Alternative on older Android
```

**Why locksettings Command:**
- Direct query to lock settings service
- Works consistently across Android 8-11
- `settings get system lockscreen.disabled` is deprecated but used as fallback

**Validation:** Screen lock must be disabled for automation (ADB can't unlock screens).

### 9. USB Debugging Check

**ADB Command:**
```bash
adb shell settings get global adb_enabled           # Returns: 1 (enabled) or 0
```

**Why Check When ADB is Already Connected:**
- Verifies setting is persisted, not just temporarily enabled
- Ensures device won't revert to disabled state on reboot
- Required for compliance documentation

### 10. App State Check

**ADB Commands:**
```bash
adb shell dumpsys package com.zhiliaoapp.musically  # Full package info
adb shell ls /data/data/com.zhiliaoapp.musically    # Check for leftover data
```

**Extracting Version:**
```bash
# From dumpsys package output:
versionName=27.5.4
```

Regex: `r"versionName=([^\s]+)"`

**Why Check Leftover Data:**
- App may be installed but never opened (no account data)
- Previous account data may still exist (privacy/compliance issue)
- Data directory presence indicates app has been configured

**Data Directory Contents:**
```
databases/
shared_prefs/
cache/
files/
```

Presence of `databases/` or `shared_prefs/` with non-empty files indicates account/configuration data.

## Test Coverage Strategy

### Edge Case Tests (18 total)

1. **Locale properties disagree** - Different values for different props (WARN)
2. **Auto-timezone enabled** - Manual timezone set but auto-timezone on (FAIL)
3. **Location off but app has permission** - The permission leak trap (FAIL)
4. **Hidden WiFi network saved** - Not visible in UI but exists (FAIL)
5. **Stale MCC trap** - SIM absent but foreign MCC cached (WARN, not FAIL)
6. **SIM present with foreign MCC** - Actual foreign SIM inserted (FAIL)
7. **Datacenter IP** - US IP but from AWS/GCP (FAIL)
8. **Device name automation pattern** - Sequential numbering (FAIL)
9. **Screen lock enabled** - Automation can't proceed (FAIL)
10. **App installed but no data** - Never configured (WARN)
11. **Multiple simultaneous failures** - Device fails 5+ checks
12. **Fully compliant device** - Passes all checks

## Production Deployment Considerations

**Performance:**
- Compliance check takes ~8-12 seconds per device
- Most time spent in `dumpsys package` iteration for location permissions
- Can optimize by caching known-safe packages

**Error Handling:**
- ADB connection drops mid-check → return partial result with status "interrupted"
- Command timeout → 10 second max per command
- Malformed output → log raw output, return WARN instead of FAIL

**Batch Validation:**
- Run compliance on all devices nightly
- Flag devices that were compliant yesterday but fail today (regression)
- Automatic ticket creation for non-compliant devices

**Compliance Drift Detection:**
- Device passes compliance on day 1
- User installs Google Maps → gains background location permission
- Nightly check catches drift, removes device from rotation
