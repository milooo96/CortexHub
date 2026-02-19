import asyncio
import logging

from redis.asyncio import Redis

from api.config import settings
from api.services.conflict import ConflictService
from api.services.embedding import EmbeddingService
from api.services.graph_store import GraphStoreService
from api.services.vector_store import VectorStoreService
from workers.celery_app import celery_app
from workers.lock import acquire_lock, release_lock

logger = logging.getLogger(__name__)


@celery_app.task(
    name="workers.tasks.conflict_scan.run_conflict_scan",
    bind=True,
    max_retries=3,
)
def run_conflict_scan(
    self,
    namespace_id: str,
    memory_id: str,
    memory_text: str,
    memory_embedding: list,
    conflict_strategy: str = "LATEST_WINS",
):
    """Scan for conflicting memories after a new memory is stored."""

    async def _run() -> None:
        redis_client = Redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
        lock_key = f"cortex:lock:conflict:{namespace_id}:{memory_id}"
        lock_token = await acquire_lock(redis_client, lock_key, ttl_seconds=300)
        if lock_token is None:
            logger.info(
                "conflict_scan.skipped_lock namespace=%s memory_id=%s",
                namespace_id,
                memory_id,
            )
            await redis_client.close()
            return

        embedding_service = EmbeddingService(settings)
        await embedding_service.initialize()

        vector_store = VectorStoreService(settings, embedding_service, redis_client)
        await vector_store.initialize()

        graph_store = GraphStoreService(settings)
        await graph_store.initialize()

        conflict_service = ConflictService(settings)

        try:
            embedding = memory_embedding
            if not isinstance(embedding, list) or not embedding:
                embedding = await embedding_service.embed(memory_text)

            detected, conflict_ids = await conflict_service.check_and_flag(
                namespace_id=namespace_id,
                memory_id=memory_id,
                text=memory_text,
                embedding=embedding,
                vector_store=vector_store,
                graph_store=graph_store,
                conflict_strategy=conflict_strategy,
            )

            if detected:
                logger.info(
                    "Conflict detected for memory_id=%s: conflicting_ids=%s",
                    memory_id,
                    conflict_ids,
                )
            else:
                logger.debug(
                    "No conflicts detected for memory_id=%s in namespace=%s",
                    memory_id,
                    namespace_id,
                )

        finally:
            await graph_store.close()
            await vector_store.close()
            await release_lock(redis_client, lock_key, lock_token)
            await redis_client.close()

    try:
        asyncio.run(_run())
    except Exception as exc:
        logger.error(
            "Conflict scan failed for memory_id=%s namespace=%s: %s",
            memory_id,
            namespace_id,
            exc,
        )
        raise self.retry(exc=exc, countdown=60)
