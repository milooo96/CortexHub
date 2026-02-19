import asyncio
import logging
import math
from datetime import datetime, timezone

from redis.asyncio import Redis

from api.config import settings
from workers.celery_app import celery_app
from workers.lock import acquire_lock, release_lock

logger = logging.getLogger(__name__)

_DECAY_LAMBDAS: dict[str, float] = {
    "short_term": 0.693,
    "mid_term": 0.099,
    "long_term": 0.010,
    "episodic": 0.050,
    "semantic": 0.001,
}

_ARCHIVE_THRESHOLD = 0.05
_SCROLL_LIMIT = 100


def compute_decay(memory_type: str, days: float) -> float:
    lam = _DECAY_LAMBDAS.get(memory_type, _DECAY_LAMBDAS["mid_term"])
    return math.exp(-lam * days)


@celery_app.task(name="workers.tasks.decay_update.run_decay_update")
def run_decay_update():
    async def _run() -> None:
        from qdrant_client import AsyncQdrantClient

        redis_client = Redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
        lock_key = "cortex:lock:decay_update"
        lock_token = await acquire_lock(redis_client, lock_key, ttl_seconds=3600)
        if lock_token is None:
            logger.info("decay_update.skipped_lock")
            await redis_client.close()
            return

        client = AsyncQdrantClient(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
        )

        try:
            collections_response = await client.get_collections()
            now = datetime.now(timezone.utc)

            for collection_info in collections_response.collections:
                collection_name = collection_info.name
                if not collection_name.endswith("_memories"):
                    continue

                logger.info("Starting decay update for collection: %s", collection_name)
                offset = None
                total_updated = 0
                total_archived = 0

                while True:
                    results, next_offset = await client.scroll(
                        collection_name=collection_name,
                        limit=_SCROLL_LIMIT,
                        offset=offset,
                        with_payload=True,
                        with_vectors=False,
                    )

                    if not results:
                        break

                    for point in results:
                        payload = point.payload or {}
                        memory_type = payload.get("memory_type", "mid_term")
                        raw_ts_value = payload.get(
                            "last_accessed",
                            payload.get("created_at", now.isoformat()),
                        )
                        raw_ts = raw_ts_value if isinstance(raw_ts_value, str) else now.isoformat()

                        try:
                            last_accessed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                            if last_accessed.tzinfo is None:
                                last_accessed = last_accessed.replace(tzinfo=timezone.utc)
                        except (ValueError, AttributeError):
                            last_accessed = now

                        days_since = (now - last_accessed).total_seconds() / 86400.0
                        new_decay_score = compute_decay(memory_type, days_since)

                        update_payload: dict = {"decay_score": new_decay_score}
                        already_archived = bool(payload.get("archived", False))
                        if new_decay_score < _ARCHIVE_THRESHOLD and not already_archived:
                            update_payload["archived"] = True
                            total_archived += 1

                        await client.set_payload(
                            collection_name=collection_name,
                            payload=update_payload,
                            points=[point.id],
                        )
                        total_updated += 1

                    offset = next_offset
                    if offset is None:
                        break

                logger.info(
                    "Decay update complete for %s: updated=%d, newly_archived=%d",
                    collection_name,
                    total_updated,
                    total_archived,
                )

        finally:
            await client.close()
            await release_lock(redis_client, lock_key, lock_token)
            await redis_client.close()

    asyncio.run(_run())
