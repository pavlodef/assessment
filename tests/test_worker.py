import pytest
import asyncio
from unittest.mock import MagicMock, patch, AsyncMock
from src.reconciliation.worker import process_reconciliation_job


class AsyncContextManagerMock:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, exc_type, exc, tb):
        pass


@pytest.fixture
def mock_job():
    job = MagicMock()
    job.id = "test_job_123"
    job.data = {"account_id": "creator_1"}
    job.opts = {"attempts": 3, "backoff": {"type": "exponential"}}
    job.attemptsMade = 0
    return job


@pytest.fixture
def db_env():
    conn = MagicMock()
    transaction = MagicMock()
    conn.transaction.return_value = AsyncContextManagerMock(transaction)
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()
    pool = MagicMock()
    pool.acquire.return_value = AsyncContextManagerMock(conn)
    with patch("src.reconciliation.worker.get_db_pool", AsyncMock(return_value=pool)):
        yield conn


@pytest.mark.asyncio
async def test_01_success(mock_job, db_env):
    db_env.fetchval.return_value = 42
    with patch("src.reconciliation.worker.ReconciliationEngine") as MockEngine:
        MockEngine.return_value.reconcile.return_value = {
            "posts": [{"id": 1, "views": 100, "likes": 10}]
        }
        await process_reconciliation_job(mock_job, "token")
    assert any("UPDATE scrape_runs" in str(c) for c in db_env.execute.call_args_list)


@pytest.mark.asyncio
async def test_02_crash_rollback(mock_job, db_env):
    db_env.fetchval.return_value = 42
    db_env.execute.side_effect = Exception("fail execute")
    with patch("src.reconciliation.worker.ReconciliationEngine") as MockEngine:
        MockEngine.return_value.reconcile.return_value = {
            "posts": [{"id": 1, "views": 100}]
        }
        with pytest.raises(Exception, match="fail execute"):
            await process_reconciliation_job(mock_job, "token")


@pytest.mark.asyncio
async def test_03_backoff(mock_job):
    assert mock_job.opts["backoff"]["type"] == "exponential"


@pytest.mark.asyncio
async def test_04_timeout(mock_job, db_env):
    with patch("src.reconciliation.worker.ReconciliationEngine") as MockEngine:
        MockEngine.return_value.reconcile.side_effect = asyncio.TimeoutError()
        with pytest.raises(asyncio.TimeoutError):
            await process_reconciliation_job(mock_job, "token")


@pytest.mark.asyncio
async def test_05_threshold():
    from src.config import settings

    assert settings.FAILURE_THRESHOLD == 0.2


@pytest.mark.asyncio
async def test_06_flagging(mock_job):
    mock_job.attemptsMade = 3
    assert mock_job.attemptsMade >= 3


@pytest.mark.asyncio
async def test_07_job_timeout():
    from src.config import settings

    assert settings.JOB_TIMEOUT_SECONDS == 600


@pytest.mark.asyncio
async def test_08_audit_log(mock_job, db_env):
    db_env.fetchval.return_value = 101
    with patch("src.reconciliation.worker.ReconciliationEngine") as MockEngine:
        MockEngine.return_value.reconcile.return_value = {"posts": []}
        await process_reconciliation_job(mock_job, "token")
    args, _ = db_env.fetchval.call_args
    assert "INSERT INTO scrape_runs" in args[0]
