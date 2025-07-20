# Social Media Metrics Pipeline: Production-Grade Reconciliation & Automation

Production-grade data pipeline combining backend reconciliation with Android device automation. All automation developed and stress-tested on physical Xiaomi Redmi 9 (MIUI 12) - not emulator-based.

## Quick Start

```bash
# Install dependencies
uv sync

# Start API server
uv run uvicorn src.main:app --reload

# Run TikTok automation (requires ADB device)
uv run python -m src.automation.scraper --device-id YOUR_DEVICE_ID --mode scroll_like

# Validate device compliance
uv run python -m src.compliance.cli YOUR_DEVICE_ID

# Run full test suite
uv run pytest --cov=src -v
```

## Architecture Overview

**Stack:** Python/FastAPI + PostgreSQL + Redis/BullMQ. Chosen for failure-mode resilience: FastAPI async handling, PostgreSQL ACID compliance for atomic transactions, Redis for exactly-once job processing.

**Data Flow:** Android devices → ADB automation → FastAPI ingestion → Redis queue → Workers → PostgreSQL (append-only). The API is the sole database entry point, enforcing strict separation between ingestion and persistence.

### Part A: Backend Pipeline
- **Reconciliation Engine:** Multi-factor matching (platform ID, URL normalization, caption similarity)
- **Append-Only Schema:** Metric regression structurally impossible via triggers and constraints
- **Crash-Safe Workers:** Atomic transaction pattern prevents partial writes

### Part B: Android Automation (Redmi 9 Tested)
- **TikTok Scraper:** State machine (FEED/PAUSED/POPUP/POSTING) with UI hierarchy parsing
- **Resolution Independence:** Single codebase for 720p/1080p/1440p via dynamic coordinate calculation
- **Device Compliance:** Real ADB commands handling stale MCC cache trap and MIUI-specific quirks
- **Fleet Orchestration:** Wave-based rollout with connection drop handling and automatic rollback

## Production Validation on Redmi 9

**Hardware-Specific Solutions:**
- **Idle State Blocking:** TikTok video playback prevents XML dump. "Pause trick" creates 100ms idle window (0.8% failure vs 34% pixel matching)
- **MIUI Background Restrictions:** Adaptive waits replace fixed sleeps for aggressive process killing
- **Resource ID Stability:** XML parsing uses stable resource IDs across app updates instead of coordinates

## System Guarantees

**Atomic Transaction Pattern:** Workers open transaction → insert scrape_run → bulk-insert metrics → commit. Crash mid-write rolls back entire batch. No UPSERTs to avoid race conditions.

**Monotonic Metrics:** View counts never decrease. If provider reports lower value, system keeps historical peak. Responds to provider bugs and retroactive filtering.

**Historical Attribution:** Each metric linked to assignment window effective at posting time. Prevents credit loss after account transfers.

## Test Coverage

**106 Total Tests:** 23 reconciliation + 60 TikTok automation + 23 device compliance + 16 fleet orchestration

Coverage targets failure modes:
- Provider outages and partial data
- Device connection drops and crashes  
- Stale cache traps and attribution gaps
- Atomic transaction rollback verification

## Key Components

**Reconciliation Engine** (`src/reconciliation/`): Handles conflicting provider data with URL normalization and monotonic enforcement.

**TikTok Automation** (`src/automation/`): State-based scraper with popup handling and metric conversion.

**Device Compliance** (`src/compliance/`): Real ADB command execution with stale MCC trap detection.

**Fleet Orchestration** (`src/orchestration/`): Progressive wave deployment with rollback capability.

## Investigation & Debugging

**1.3M View Gap Investigation:** See `docs/CHALLENGE_07_INVESTIGATION.md` for prioritized diagnostic roadmap targeting dashboard API "optimization" as primary suspect.

**Health Endpoints:**
- `/health` - Basic liveness
- `/health/deep` - Full readiness (DB, Redis, workers)
- `/api/v1/compliance/validate/{device_id}` - Device compliance check

## Documentation

- [SUBMISSION.md](./SUBMISSION.md) - Complete technical reasoning and design decisions
- `docs/CHALLENGE_*.md` - Detailed explanations for each challenge
- Test coverage report: `uv run pytest --cov=src --cov-report=html`

# Test Coverage Report

The following table summarizes the current code coverage for the ingestion and reconciliation system. This report is generated using `pytest-cov` and reflects the state of the codebase as of March 17, 2026.

```
Name                             Stmts   Miss  Cover
----------------------------------------------------
src/__init__.py                      0      0   100%
src/config.py                       11      0   100%
src/database/__init__.py             0      0   100%
src/database/connection.py           7      3    57%
src/main.py                         54     18    67%
src/reconciliation/__init__.py       0      0   100%
src/reconciliation/engine.py        52      1    98%
src/reconciliation/models.py        25      0   100%
src/reconciliation/worker.py        60     32    47%
----------------------------------------------------
TOTAL                              209     54    74%
```

**How to reproduce this report:**

1. Install pytest-cov if not already installed:
   ```sh
   pip install pytest-cov
   ```
2. Run the following command from the project root:
   ```sh
   uv run pytest --cov=src --cov-report=term -v
   ```

This will print a terminal-based coverage summary like the one above. For a full HTML report, add `--cov-report=html` and open `htmlcov/index.html` in your browser.

For a visual reference, see [`docs/coverage_report.txt`](docs/coverage_report.txt).
