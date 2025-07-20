# Social Media Reconciliation Engine

This project is built for high-throughput, crash-resilient ingestion and reconciliation of social media metrics. The architecture is unapologetically pragmatic: every design choice is made to minimize the risk of metric regression, partial writes, or silent data loss in a production environment.

The [system architecture diagram](docs/db_schema.png) lays out the data flow: Android devices feed raw data through an ADB/Python automation layer, which hands off to a FastAPI service. The API is the only entry point to the database, enforcing a strict boundary between ingestion and persistence. Redis (via BullMQ) acts as a distributed queue, decoupling ingestion spikes from downstream processing. Workers consume jobs from Redis, perform reconciliation, and write results to Postgres in a single atomic transaction. This separation is not just for scale-it's a deliberate move to isolate failure domains and make backpressure visible.

PostgreSQL is configured as an append-only immutable ledger. UPDATE and DELETE are structurally impossible, enforced by triggers and role permissions. This is not dogma-it's a direct response to real-world incidents where metric regression or accidental deletes went undetected for weeks. The schema is designed to make bad data structurally impossible, not just unlikely.

The [worker sequence diagram](docs/worker_flow.png) makes the transaction boundary explicit. The worker fetches a job, opens a transaction, inserts a new scrape_run, bulk-inserts metric_snapshots, and only then commits. If the process crashes mid-write, Postgres rolls back the entire batch. No partial data, no silent corruption. This is why we avoid UPSERTs and multi-step upserts: they introduce race conditions and make it impossible to reason about data provenance after a crash.

Testing is not an afterthought. The [coverage report](docs/coverage_report.txt) shows 74%+ coverage across 23 tests, including edge cases like provider outages, partial data, and crash recovery. All tests are async-compatible and run against a real or containerized Postgres/Redis stack. We don't just test the happy path-failure modes are first-class citizens in this codebase.

For a deep-dive into the reconciliation logic, schema trade-offs, and worker resilience patterns, see [SUBMISSION.md](./SUBMISSION.md). Visuals and contract-level requirements are in the `docs/` folder.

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
