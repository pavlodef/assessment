from fastapi import FastAPI, status, Body
from fastapi.responses import JSONResponse
import asyncpg
import redis.asyncio as aioredis
from src.config import settings
from src.reconciliation.scrape_models import ScrapeJob
import json

app = FastAPI()


@app.get("/health", tags=["Monitoring"])
async def health():
    """Simple liveness probe. Does not check dependencies."""
    return {"status": "ok"}


@app.get("/health/deep", tags=["Monitoring"])
async def ready():
    """Deep readiness probe. Checks DB, Redis, and BullMQ worker presence."""
    checks = {"api": "ok"}
    status_code = 200

    try:
        conn = await asyncpg.connect(settings.DATABASE_URL)
        await conn.close()
        checks["postgresql"] = "ok"
    except Exception as e:
        checks["postgresql"] = f"error: {str(e)}"
        status_code = 503

    try:
        redis = await aioredis.from_url(settings.REDIS_URL)
        await redis.ping()
        checks["redis"] = "ok"
        try:
            worker_count = await redis.scard("bull:reconciliation:workers")
            if worker_count > 0:
                checks["worker"] = "active"
            else:
                checks["worker"] = "no_active_workers"
                status_code = 503
        except Exception as e:
            checks["worker"] = f"error: {str(e)}"
            status_code = 503
        await redis.close()
    except Exception as e:
        checks["redis"] = f"error: {str(e)}"
        checks["worker"] = "error: redis_unavailable"
        status_code = 503

    for key in ["api", "postgresql", "redis", "worker"]:
        if checks.get(key) not in ("ok", "active"):
            status_code = 503
            break

    return JSONResponse(content=checks, status_code=status_code)


@app.get("/metrics/summary", tags=["Business Logic"])
async def metrics_summary():
    """Get the highest recorded views and likes per post."""
    try:
        pool = await asyncpg.create_pool(settings.DATABASE_URL)
        async with pool.acquire() as conn:
            result = await conn.fetch(
                """
                SELECT post_id, MAX(views) AS max_views, MAX(likes) AS max_likes
                FROM metric_snapshots
                GROUP BY post_id
                """
            )
        await pool.close()
        summary = [
            {
                "post_id": r["post_id"],
                "max_views": r["max_views"],
                "max_likes": r["max_likes"],
            }
            for r in result
        ]
        return {"summary": summary}
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=500)


@app.post("/api/v1/scrape", status_code=status.HTTP_202_ACCEPTED, tags=["Ingestion"])
async def enqueue_scrape_job(job: ScrapeJob = Body(...)):
    """Accepts a scrape job and enqueues it for async processing."""
    redis = await aioredis.from_url(settings.REDIS_URL)
    try:
        job_data = job.model_dump()
        await redis.rpush("reconciliation-queue", json.dumps(job_data, default=str))
        return JSONResponse(content={"detail": "Job enqueued"}, status_code=status.HTTP_202_ACCEPTED)
    finally:
        await redis.close()
