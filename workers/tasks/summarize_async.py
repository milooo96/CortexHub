import asyncio
import logging

from redis.asyncio import Redis

from api.config import settings
from workers.celery_app import celery_app
from workers.lock import acquire_lock, release_lock

logger = logging.getLogger(__name__)

SUMMARIZE_TRIGGER_COUNT = getattr(settings, "SUMMARIZE_TRIGGER_COUNT", 50)
SHORT_TERM_COMPRESS_COUNT = 30
MID_TERM_COMPRESS_COUNT = 10
SHORT_TERM_MIN = 10
MID_TERM_MIN = 10


@celery_app.task(
    name="workers.tasks.summarize_async.run_summarize",
    bind=True,
    max_retries=2,
)
def run_summarize(self, namespace_id: str, project_id: str, agent_id: str):
    async def _run() -> None:
        from api.services.embedding import EmbeddingService
        from api.services.summarizer import SummarizerService
        from api.services.vector_store import VectorStoreService

        redis_client = Redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        lock_key = f"cortex:lock:summarize:{namespace_id}:{project_id}"
        lock_token = await acquire_lock(redis_client, lock_key, ttl_seconds=600)
        if lock_token is None:
            logger.info(
                "summarize.skipped_lock namespace=%s project=%s",
                namespace_id,
                project_id,
            )
            await redis_client.close()
            return

        embedding_service = EmbeddingService(settings)
        await embedding_service.initialize()

        vector_store = VectorStoreService(settings, embedding_service, redis_client)
        await vector_store.initialize()
        summarizer = SummarizerService(settings)

        dummy_embedding = [0.0] * settings.VECTOR_SIZE

        try:
            short_term_chunks = await vector_store.query(
                namespace_id=namespace_id,
                query_embedding=dummy_embedding,
                top_k=SHORT_TERM_COMPRESS_COUNT,
                project_id=project_id,
                memory_types=["short_term"],
                update_access=False,
            )

            if len(short_term_chunks) >= SHORT_TERM_MIN:
                summary_text = await summarizer.summarize(
                    [chunk["text"] for chunk in short_term_chunks],
                    level="standard",
                )
                summary_result = await vector_store.store(
                    namespace_id=namespace_id,
                    agent_id=agent_id,
                    project_id=project_id,
                    text=summary_text,
                    memory_type="mid_term",
                    importance=0.7,
                    tags=["auto_summary", "compressed"],
                    metadata={
                        "source_count": len(short_term_chunks),
                        "compressed_from": "short_term",
                    },
                )
                summary_id = summary_result["memory_id"]
                for chunk in short_term_chunks:
                    await vector_store.update_payload(
                        namespace_id=namespace_id,
                        memory_id=chunk["memory_id"],
                        updates={"archived": True, "compressed_into": summary_id},
                    )

            mid_term_chunks = await vector_store.query(
                namespace_id=namespace_id,
                query_embedding=dummy_embedding,
                top_k=MID_TERM_COMPRESS_COUNT,
                project_id=project_id,
                memory_types=["mid_term"],
                update_access=False,
            )

            if len(mid_term_chunks) >= MID_TERM_MIN:
                lt_summary = await summarizer.summarize(
                    [chunk["text"] for chunk in mid_term_chunks],
                    level="detailed",
                )
                lt_result = await vector_store.store(
                    namespace_id=namespace_id,
                    agent_id=agent_id,
                    project_id=project_id,
                    text=lt_summary,
                    memory_type="long_term",
                    importance=0.9,
                    tags=["auto_summary", "long_term_compressed"],
                    metadata={
                        "source_count": len(mid_term_chunks),
                        "compressed_from": "mid_term",
                    },
                )
                lt_id = lt_result["memory_id"]
                for chunk in mid_term_chunks:
                    await vector_store.update_payload(
                        namespace_id=namespace_id,
                        memory_id=chunk["memory_id"],
                        updates={"archived": True, "compressed_into": lt_id},
                    )

            await vector_store.invalidate_query_cache(namespace_id, project_id)
        finally:
            await vector_store.close()
            await release_lock(redis_client, lock_key, lock_token)
            await redis_client.close()

    try:
        asyncio.run(_run())
    except Exception as exc:
        logger.error(
            "Summarization failed for namespace=%s project=%s: %s",
            namespace_id,
            project_id,
            exc,
        )
        raise self.retry(exc=exc, countdown=120)
