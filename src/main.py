from fastapi import FastAPI, HTTPException, status, Body
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from datetime import datetime, timezone
import json
import logging
import asyncpg
import redis.asyncio as aioredis

from src.config import settings
from src.database.connection import get_db_pool
from src.reconciliation.scrape_models import ScrapeJob
from src.compliance.validator import DeviceComplianceValidator

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Social Media Reconciliation API", version="1.0.0")


@app.get("/health", tags=["Monitoring"])
async def health():
    """Simple liveness probe. Does not check dependencies."""
    return {"status": "ok"}


@app.get("/health/deep", tags=["Monitoring"])
async def deep_health_check():
    """Comprehensive health check including database, Redis, and worker presence."""
    health_status = {"status": "healthy", "checks": {}}

    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        health_status["checks"]["database"] = "ok"
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        health_status["status"] = "unhealthy"
        health_status["checks"]["database"] = f"error: {str(e)}"

    try:
        redis = await Redis.from_url(settings.REDIS_URL)
        await redis.ping()
        await redis.aclose()
        health_status["checks"]["redis"] = "ok"
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        health_status["status"] = "unhealthy"
        health_status["checks"]["redis"] = f"error: {str(e)}"

    try:
        redis = await Redis.from_url(settings.REDIS_URL)
        worker_count = await redis.scard("bull:reconciliation:workers")
        await redis.aclose()
        health_status["checks"]["workers"] = (
            f"{worker_count} registered" if worker_count > 0 else "none registered"
        )
        if worker_count == 0:
            health_status["status"] = "degraded"
    except Exception as e:
        logger.error(f"Worker presence check failed: {e}")
        health_status["checks"]["workers"] = f"error: {str(e)}"

    return JSONResponse(content=health_status)


@app.get("/api/v1/compliance/validate/{device_id}")
async def validate_device_compliance(
    device_id: str, target_package: str = "com.zhiliaoapp.musically"
):
    """
    Validate device compliance before entering production rotation.
    
    Returns compliance status with detailed check results.
    """
    try:
        validator = DeviceComplianceValidator(device_id, target_package)
        result = await validator.validate()
        
        return {
            "device_id": result.device_id,
            "pass_overall": result.pass_overall,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "checks": [
                {
                    "name": check.name,
                    "status": check.status.value,
                    "message": check.message,
                }
                for check in result.checks
            ],
            "failures": [
                {"name": f.name, "message": f.message} for f in result.failures
            ],
            "warnings": [
                {"name": w.name, "message": w.message} for w in result.warnings
            ],
        }
    except Exception as e:
        logger.error(f"Compliance validation failed for {device_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Validation error: {str(e)}")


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
