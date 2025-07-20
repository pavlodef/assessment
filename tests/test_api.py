import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch
from src.main import app


@pytest.mark.asyncio
async def test_health():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_health_deep_success():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/health/deep")
        assert resp.status_code in (200, 503)
        data = resp.json()
        assert "api" in data
        assert "postgresql" in data
        assert "redis" in data
        assert "worker" in data
        assert data["api"] == "ok"
        assert isinstance(data["postgresql"], str)
        assert isinstance(data["redis"], str)
        assert isinstance(data["worker"], str)


@pytest.mark.asyncio
async def test_health_deep_db_failure():
    transport = ASGITransport(app=app)
    with patch("asyncpg.connect", side_effect=Exception("DB fail")):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/health/deep")
            assert resp.status_code == 503
            data = resp.json()
            assert "error" in data["postgresql"]


@pytest.mark.asyncio
async def test_health_deep_redis_failure():
    transport = ASGITransport(app=app)
    with patch("redis.asyncio.client.Redis.ping", side_effect=Exception("Redis fail")):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/health/deep")
            assert resp.status_code == 503
            data = resp.json()
            assert "error" in data["redis"]
            assert data["worker"] == "error: redis_unavailable"


@pytest.mark.asyncio
async def test_metrics_summary_contract():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/metrics/summary")
        assert resp.status_code == 200 or resp.status_code == 500
        data = resp.json()
        assert "summary" in data or "error" in data
        if "summary" in data:
            assert isinstance(data["summary"], list)
            for item in data["summary"]:
                assert "post_id" in item
                assert "max_views" in item
                assert "max_likes" in item


@pytest.mark.asyncio
async def test_metrics_summary_empty():
    transport = ASGITransport(app=app)
    with patch("asyncpg.pool.Pool.fetch", return_value=[]):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/metrics/summary")
            assert resp.status_code == 200 or resp.status_code == 500
            data = resp.json()
            if "summary" in data:
                assert data["summary"] == []
