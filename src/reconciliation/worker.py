import asyncio
import logging
import uuid
import signal
import redis.asyncio as aioredis
from bullmq import Worker, Job
from src.config import settings
from src.database.connection import get_db_pool
from src.reconciliation.engine import ReconciliationEngine

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("reconciliation_worker")


async def process_reconciliation_job(job: Job, token: str):
    """
    Atomic Unit of Work.
    Uses PostgreSQL transactions to ensure crash-safety.
    If the worker is killed mid-write, the transaction rolls back,
    preventing partial or duplicated data.
    """
    pool = await get_db_pool()
    engine = ReconciliationEngine()

    async with pool.acquire() as conn:
        async with conn.transaction():
            run_id = await conn.fetchval(
                "INSERT INTO scrape_runs (started_at, provider) VALUES (NOW(), 'bullmq_worker') RETURNING id"
            )

            try:
                result = engine.reconcile([], [], [], [])

                for post in result["posts"]:
                    await conn.execute(
                        """INSERT INTO metric_snapshots (post_id, run_id, views, likes, provider)
                           VALUES ($1, $2, $3, $4, $5)""",
                        post["id"],
                        run_id,
                        post["views"],
                        post.get("likes", 0),
                        "reconciled",
                    )

                await conn.execute(
                    "UPDATE scrape_runs SET finished_at = NOW() WHERE id = $1", run_id
                )
                logger.info(f"Job {job.id} processed successfully. Run ID: {run_id}")

            except Exception as e:
                logger.error(f"Critical error during job {job.id} processing: {str(e)}")
                raise e


async def start():
    logger.info("Starting worker node...")
    try:
        worker_id = str(uuid.uuid4())
        redis = await aioredis.from_url(settings.REDIS_URL)
        logger.info("Connected to Redis")
        await redis.sadd("bull:reconciliation:workers", worker_id)
        logger.info(f"Registered worker {worker_id} in Redis")

        async def cleanup(*_):
            logger.info(f"Cleaning up worker {worker_id} from Redis...")
            try:
                await redis.srem("bull:reconciliation:workers", worker_id)
                await redis.aclose()
            except Exception as e:
                logger.error(f"Error during cleanup: {e}")

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(cleanup()))

        Worker(
            "reconciliation-queue",
            process_reconciliation_job,
            {"connection": settings.REDIS_URL},
        )
        logger.info("Worker started and waiting for jobs.")

        try:
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            await cleanup()
        except KeyboardInterrupt:
            await cleanup()
    except Exception as e:
        logger.error(f"Fatal error in worker: {e}")


if __name__ == "__main__":
    try:
        asyncio.run(start())
    except KeyboardInterrupt:
        logger.info("Worker stopped manually.")
