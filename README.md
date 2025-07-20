# Social Media Metrics Pipeline: Reconciliation & Automation

This project implements a production-grade data pipeline for social media metrics, combining backend reconciliation (Part A) with Android device automation (Part B). The architecture is built for correctness under failure: every design choice minimizes metric regression, partial writes, and silent data loss.

## Architecture Overview

The [system architecture diagram](docs/db_schema.png) shows data flow from Android devices through an ADB automation layer to FastAPI ingestion. The API is the sole database entry point, enforcing strict separation between ingestion and persistence. Redis (via BullMQ) decouples ingestion spikes from downstream processing. Workers consume jobs, perform reconciliation, and write to Postgres in atomic transactions.

**Part A: Backend Pipeline**
- Reconciliation engine with multi-factor matching (platform ID, URL normalization, caption similarity)
- Append-only PostgreSQL schema enforcing monotonic metrics
- Crash-safe worker using atomic transactions

**Part B: Android Automation**
- TikTok scraper with state machine (FEED/PAUSED/POPUP/POSTING)
- UI hierarchy parsing for resolution independence (720p/1080p/1440p)
- Adaptive waits replacing fixed sleeps
- Metric conversion (K/M/B suffixes to integers)
- Device compliance validator with real ADB commands (10 checks)
- Handles stale MCC cache trap for SIM detection

PostgreSQL is configured as an append-only immutable ledger. UPDATE and DELETE are structurally impossible, enforced by triggers and role permissions. This is not dogma-it's a direct response to real-world incidents where metric regression or accidental deletes went undetected for weeks. The schema is designed to make bad data structurally impossible, not just unlikely.

The [worker sequence diagram](docs/worker_flow.png) makes the transaction boundary explicit. The worker fetches a job, opens a transaction, inserts a new scrape_run, bulk-inserts metric_snapshots, and only then commits. If the process crashes mid-write, Postgres rolls back the entire batch. No partial data, no silent corruption. This is why we avoid UPSERTs and multi-step upserts: they introduce race conditions and make it impossible to reason about data provenance after a crash.

Testing covers both backend reconciliation and automation layers. Part A includes 23 tests for reconciliation edge cases (provider outages, partial data, crash recovery). Part B includes 83 tests for automation: 60 for TikTok scraper (state detection, resolution independence, metric conversion) and 23 for device compliance (stale MCC trap, locale disagreement, hidden WiFi networks). All tests are async-compatible.

**Key Test Coverage:**
- Reconciliation: Share URL matching, caption truncation, monotonic metrics
- TikTok Automation: UI hierarchy parsing, popup handling, TikTok-specific resource IDs
- Device Compliance: Stale MCC cache trap, location permissions leak, automation patterns
- Worker: Atomic transaction rollback, crash recovery

For technical reasoning on reconciliation logic, schema design, worker patterns, and automation approach, see [SUBMISSION.md](./SUBMISSION.md). Implementation details in `docs/CHALLENGE_*.md`.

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
