# Challenge 06: Fleet Orchestrator - Technical Explanation

## Wave Strategy and Progressive Rollout

The orchestrator uses a **progressive wave-based deployment** to minimize blast radius while maximizing throughput:

### Wave 1: Canary with Version Coverage
- **Size:** 4 devices (one per Android version: 8, 9, 10, 11)
- **Selection criteria:** Idle devices with good connection quality
- **Failure tolerance:** Zero. Any failure in Wave 1 halts the entire rollout
- **Rationale:** Wave 1 validates that the configuration script works across all Android versions before touching the broader fleet. A Wave 1 failure indicates a fundamental compatibility problem that would affect many devices.

### Wave 2+: Progressive Scaling
- **Wave 2:** 20 devices
- **Wave 3+:** Progressively larger (1.5x multiplier)
- **Failure tolerance:** 2% failure rate threshold
- **Rationale:** After Wave 1 proves version compatibility, scale up aggressively but with guardrails. The 2% threshold allows for occasional network hiccups or device-specific quirks without halting, while catching systemic problems.

## Connection Drop vs. Failure: Critical Distinction

**Interrupted devices are NOT counted as failures.** This is intentional:

- **Connection drop:** Network issue, device reboot, proxy problem → mark as `INTERRUPTED`
- **Configuration failure:** Script throws exception, compliance fails → mark as `FAILED`

**Why this matters:** A wave with 3 connection drops and 0 configuration failures has 0% failure rate and continues. A wave with 0 connection drops and 1 configuration failure has 5% failure rate (if 20 devices) and triggers rollback.

Connection drops are retried 3 times with exponential backoff. If still unreachable, the device is skipped (not failed) and flagged for manual review.

## Rollback Mechanism

Rollback is **automatic and atomic per-wave:**

1. **Trigger:** Failure rate exceeds 2% for Wave 2+
2. **Scope:** All devices in the current wave, regardless of individual status
3. **Method:** Restore pre-snapshot configuration captured during pre-flight
4. **State update:** Devices moved from `SUCCEEDED` → `ROLLED_BACK`

**Why rollback the entire wave and not just failed devices?**

A high failure rate suggests the configuration script has a problem that affects multiple devices. Rolling back only the failed devices leaves successful devices in an inconsistent state with the rest of the fleet. Rolling back the entire wave maintains fleet homogeneity.

## Pre-Flight Checks: Defense in Depth

Before touching any device:

1. **API status check:** Query device API for current task and connection quality
2. **Busy check:** Reject if `current_task != null` (device running campaign)
3. **Connection quality check:** Reject if offline, warn if flaky
4. **Ping test:** ADB-level connectivity verification
5. **Echo test:** `adb shell echo test` confirms shell access
6. **Configuration snapshot:** Capture current state for potential rollback

**Why both API check and ADB ping/echo?**

The API shows last-known status (could be stale). The ping/echo tests verify real-time ADB connectivity. A device can be marked "good" in the API but unreachable via ADB if the proxy failed.

## Post-Flight Compliance Validation

After applying configuration, the orchestrator re-runs the **Challenge 05 compliance validator** on each device. A device that was successfully updated but fails compliance is marked as `FAILED`.

**Example failure scenario:**
- Configuration script sets `persist.sys.timezone=America/New_York`
- Script succeeds (no exception)
- Post-flight compliance check runs and finds `auto_time_zone=1` (should be 0)
- Device marked as `FAILED` because the outcome is non-compliant

This catches configuration scripts that don't actually achieve their intended result.

## Real-Time Status Dashboard

The orchestrator exposes `get_status_dashboard()` returning:

```json
{
  "total_devices": 50,
  "current_wave": 2,
  "waves_completed": 1,
  "pending": 30,
  "in_progress": 5,
  "succeeded": 14,
  "failed": 1,
  "interrupted": 0,
  "rolled_back": 0,
  "halted": false,
  "success_rate": 0.93
}
```

**Success rate calculation:** `succeeded / (total - pending)`

This excludes pending devices (not yet attempted) and interrupted devices (network issues, not configuration failures).

## Production Considerations

### Timezone-Aware Deployment Windows

The orchestrator does not currently enforce timezone windows, but production deployment should:

1. Check on-site staff availability before starting Wave 1
2. If Wave 1 fails outside staff hours, halt and alert (don't auto-rollback)
3. Schedule Wave 2+ during staff availability windows

### Device Heterogeneity Handling

Android versions 8-11 have different:
- ADB command syntax (especially `settings` provider)
- Available shell commands (`locksettings` on 10+, not on 8)
- Permission models (runtime permissions on 6+, install-time on 5-)

**Wave 1's one-device-per-version strategy validates all variants.** If the script uses Android 10+ commands that fail on Android 8, Wave 1 catches it immediately.

### Concurrent Wave Execution

Current implementation runs waves sequentially. Production could run multiple waves concurrently with careful device locking to prevent:
- Two waves attempting to update the same device
- Resource exhaustion on the ADB proxy
- Exceeding on-site staff capacity to handle bricked devices

### Stale Configuration Snapshots

Snapshots are captured immediately before update. If a device was already misconfigured before the rollout, rollback restores the misconfiguration.

**Mitigation:** Run compliance validation before rollout starts. Exclude non-compliant devices from all waves, flag for manual fix.

## Test Coverage

16 tests covering:

1. **Wave planning:** One device per version, skip busy/offline devices
2. **Wave 1 halt:** Single failure stops everything
3. **Wave 2+ continue:** Single failure allowed if < 2%
4. **Connection retry:** 3 attempts before marking interrupted
5. **Interrupted vs failed:** Connection drops don't count as failures
6. **Rollback trigger:** High failure rate triggers automatic rollback
7. **Rollback scope:** Entire wave rolled back, not just failed devices
8. **Compliance validation:** Post-flight compliance failure = device failure
9. **Pre-flight checks:** Busy, offline, connection tests
10. **Status dashboard:** Real-time metrics

## Why This Approach Over Alternatives

**Alternative 1: All devices at once**
- Problem: A bad script bricks entire fleet simultaneously
- On-site recovery for 100 devices is impossible

**Alternative 2: One device at a time**
- Problem: 100 devices × 2 minutes each = 3+ hours
- Too slow for production

**Alternative 3: Fixed batch size (e.g., always 20)**
- Problem: Early batches with failures waste time
- Wave 1 should be small (validation), later waves can be large (throughput)

**Alternative 4: Manual approval between waves**
- Problem: Requires human intervention, delays rollout
- Defeats automation purpose

**Progressive wave strategy balances safety and speed:** Small Wave 1 validates, large Wave 2+ scales, automatic rollback contains failures.
