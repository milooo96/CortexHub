"""
VectorStoreService: Qdrant-backed vector storage for CortexHub memory chunks.

Design decisions:
- One Qdrant collection per namespace: "{namespace_id}_memories"
- Collections are created lazily on first store operation.
- memory_id is a deterministic UUID derived from SHA-256(text), enabling
  idempotent re-stores (same text always maps to the same point ID).
- Composite relevance scoring: cosine_sim*0.60 + importance*0.25 + decay_score*0.15
- update_payload() patches specific payload keys without triggering a
  full re-index of the vector.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    HnswConfigDiff,
    MatchAny,
    MatchValue,
    PointIdsList,
    PointStruct,
    VectorParams,
)
from redis.asyncio import Redis

from api.config import Settings
from api.services.decay import compute_decay, compute_score
from api.services.embedding import EmbeddingService


def deterministic_memory_id(text: str) -> str:
    """Derive a deterministic UUID from the SHA-256 digest of *text*."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def _checksum(text: str) -> str:
    """Return the SHA-256 hexadecimal digest of *text*."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _collection_name(namespace_id: str) -> str:
    return f"{namespace_id}_memories"


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _days_since(iso_timestamp: str) -> float:
    """Return the number of days elapsed since *iso_timestamp*."""
    try:
        ts = datetime.fromisoformat(iso_timestamp)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        delta = datetime.now(tz=timezone.utc) - ts
        return max(0.0, delta.total_seconds() / 86_400.0)
    except (ValueError, TypeError):
        return 0.0


def _normalize_for_lexical(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _lexical_score(query: str, text: str) -> float:
    """Return a lexical-overlap score in [0..1] with phrase-hit boost."""
    qn = _normalize_for_lexical(query)
    tn = _normalize_for_lexical(text)
    if not qn or not tn:
        return 0.0

    score = 0.0
    if len(qn) >= 20 and qn in tn:
        score = 1.0

    tokens = [tok for tok in qn.split(" ") if len(tok) >= 4]
    if tokens:
        unique = set(tokens)
        hit_count = sum(1 for tok in unique if tok in tn)
        coverage = hit_count / max(len(unique), 1)
        score = max(score, coverage)
        if coverage >= 0.8:
            score = max(score, min(1.0, coverage + 0.1))
    return min(score, 1.0)


class VectorStoreService:
    def __init__(
        self,
        settings: Settings,
        embedding_service: EmbeddingService,
        redis_client: Redis | None = None,
    ) -> None:
        self._settings = settings
        self._embedding_service = embedding_service
        self._redis = redis_client
        self._client: Optional[AsyncQdrantClient] = None
        # Track which collections already exist to avoid redundant API calls.
        self._known_collections: set[str] = set()

    def set_redis(self, redis_client: Redis | None) -> None:
        self._redis = redis_client

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Connect to Qdrant and warm up the known-collections cache."""
        client = AsyncQdrantClient(
            host=self._settings.QDRANT_HOST,
            port=self._settings.QDRANT_PORT,
        )
        self._client = client
        # Pre-populate the cache so _ensure_collection is a no-op for
        # collections that already exist from a previous run.
        existing = await client.get_collections()
        for col in existing.collections:
            self._known_collections.add(col.name)

    async def ping(self) -> bool:
        if self._client is None:
            return False
        await self._client.get_collections()
        return True

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _qdrant(self) -> AsyncQdrantClient:
        if self._client is None:
            raise RuntimeError("VectorStoreService has not been initialized.")
        return self._client

    @staticmethod
    def _extract_scored_points(result: Any) -> list[Any]:
        """Normalize Qdrant query responses into a list of scored points."""
        if result is None:
            return []
        if isinstance(result, list):
            return result
        points = getattr(result, "points", None)
        if isinstance(points, list):
            return points
        return []

    async def _ensure_collection(self, namespace_id: str) -> None:
        """Create the Qdrant collection for *namespace_id* if it does not exist."""
        name = _collection_name(namespace_id)
        if name in self._known_collections:
            return

        client = self._qdrant()
        existing = await client.get_collections()
        existing_names = {col.name for col in existing.collections}
        if name not in existing_names:
            await client.create_collection(
                collection_name=name,
                vectors_config=VectorParams(
                    size=self._settings.VECTOR_SIZE,
                    distance=Distance.COSINE,
                ),
                hnsw_config=HnswConfigDiff(m=16, ef_construct=100),
            )

        self._known_collections.add(name)

    def _build_filter(
        self,
        namespace_id: str,
        project_id: Optional[str],
        memory_types: Optional[list[str]],
    ) -> Optional[Filter]:
        """Build a Qdrant payload filter from optional query parameters."""
        conditions: list[Any] = [
            FieldCondition(
                key="namespace_id",
                match=MatchValue(value=namespace_id),
            )
        ]

        conditions.append(
            FieldCondition(
                key="archived",
                match=MatchValue(value=False),
            )
        )

        if project_id is not None:
            conditions.append(
                FieldCondition(
                    key="project_id",
                    match=MatchValue(value=project_id),
                )
            )

        if memory_types:
            conditions.append(
                FieldCondition(
                    key="memory_type",
                    match=MatchAny(any=memory_types),
                )
            )

        return Filter(must=conditions)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def store(
        self,
        namespace_id: str,
        agent_id: str,
        project_id: str,
        text: str,
        memory_type: str,
        importance: float,
        tags: list[str],
        metadata: dict[str, Any],
        embedding: list[float] | None = None,
    ) -> dict[str, Any]:
        """Embed *text* and upsert it into the namespace collection.

        Returns a dict containing memory_id and write status.
        """
        await self._ensure_collection(namespace_id)

        memory_id = deterministic_memory_id(text)
        collection = _collection_name(namespace_id)
        client = self._qdrant()

        # Skip storing if the memory already exists (duplication based on text).
        existing = await client.retrieve(
            collection_name=collection,
            ids=[memory_id],
            with_payload=False,
            with_vectors=False,
        )
        if existing and existing[0] is not None:
            return {"memory_id": memory_id, "status": "duplicate"}

        if embedding is None:
            embedding = await self._embedding_service.embed(text)

        now = _now_iso()
        payload: dict[str, Any] = {
            "namespace_id": namespace_id,
            "agent_id": agent_id,
            "project_id": project_id,
            "text": text,
            "memory_type": memory_type,
            "importance": float(importance),
            "decay_score": 1.0,
            "created_at": now,
            "last_accessed": now,
            "access_count": 0,
            "tags": tags or [],
            "metadata": metadata or {},
            "conflict_flags": [],
            "source": metadata.get("source", ""),
            "archived": False,
            "checksum": _checksum(text),
        }

        await client.upsert(
            collection_name=collection,
            points=[
                PointStruct(
                    id=memory_id,
                    vector=embedding,
                    payload=payload,
                )
            ],
        )

        return {"memory_id": memory_id, "status": "stored"}

    async def query(
        self,
        namespace_id: str,
        query_embedding: list[float],
        top_k: int = 10,
        project_id: Optional[str] = None,
        memory_types: Optional[list[str]] = None,
        min_score: Optional[float] = None,
        update_access: bool = True,
    ) -> list[dict[str, Any]]:
        """Search for similar memories and re-rank using composite scoring.

        Returns a list of payload dicts sorted by composite score (descending),
        each augmented with:
            - "memory_id": the point UUID
            - "cosine_sim": raw Qdrant score
            - "composite_score": final composite relevance score
        """
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections:
            # Collection does not exist yet; no results possible.
            return []

        query_filter = self._build_filter(namespace_id, project_id, memory_types)
        client = self._qdrant()

        # Fetch more candidates than top_k so re-ranking is meaningful.
        fetch_limit = max(top_k * 3, 30)
        results: list[Any]

        if hasattr(client, "query_points"):
            raw_result = await client.query_points(  # type: ignore[attr-defined]
                collection_name=collection,
                query=query_embedding,
                query_filter=query_filter,
                limit=fetch_limit,
                with_payload=True,
                with_vectors=False,
            )
            results = self._extract_scored_points(raw_result)
        elif hasattr(client, "search"):
            raw_result = await client.search(  # type: ignore[attr-defined]
                collection_name=collection,
                query_vector=query_embedding,
                query_filter=query_filter,
                limit=fetch_limit,
                with_payload=True,
                with_vectors=False,
            )
            results = self._extract_scored_points(raw_result)
        else:
            try:
                import qdrant_client as qdrant_pkg

                pkg_version = getattr(qdrant_pkg, "__version__", "unknown")
            except Exception:
                pkg_version = "unknown"
            raise RuntimeError(
                "Unsupported AsyncQdrantClient query API. Expected 'query_points' "
                "or 'search' to be available on the client. "
                f"Detected qdrant-client version: {pkg_version}."
            )

        scored: list[dict[str, Any]] = []
        for point in results:
            payload = dict(point.payload or {})
            cosine_sim = float(point.score)
            memory_type = payload.get("memory_type", "mid_term")
            importance = float(payload.get("importance", 0.5))
            last_accessed = payload.get("last_accessed", _now_iso())
            days = _days_since(last_accessed)
            decay = compute_decay(memory_type, days)
            composite = compute_score(cosine_sim, importance, decay)

            if min_score is not None and composite < min_score:
                continue

            payload["memory_id"] = str(point.id)
            payload["cosine_sim"] = cosine_sim
            payload["decay_score"] = decay
            payload["composite_score"] = composite
            scored.append(payload)

        scored.sort(key=lambda x: x["composite_score"], reverse=True)
        top_results = scored[:top_k]
        if update_access:
            await self.bump_access(namespace_id, top_results)
        return top_results

    async def query_lexical(
        self,
        namespace_id: str,
        query_text: str,
        top_k: int = 10,
        project_id: Optional[str] = None,
        memory_types: Optional[list[str]] = None,
        min_score: Optional[float] = None,
        min_lexical_score: float = 0.35,
        max_scan: int = 2500,
        batch_size: int = 256,
        update_access: bool = True,
    ) -> list[dict[str, Any]]:
        """Fallback lexical retrieval over stored text payloads.

        This is used when semantic retrieval cannot find precise phrasing.
        """
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections:
            return []
        if not query_text.strip():
            return []

        client = self._qdrant()
        query_filter = self._build_filter(namespace_id, project_id, memory_types)
        scored: list[dict[str, Any]] = []
        scanned = 0
        offset: Any = None

        while scanned < max_scan:
            try:
                points, next_offset = await client.scroll(
                    collection_name=collection,
                    scroll_filter=query_filter,
                    limit=batch_size,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
            except TypeError:
                # Older client variants accepted `query_filter`.
                points, next_offset = await client.scroll(
                    collection_name=collection,
                    query_filter=query_filter,
                    limit=batch_size,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )

            if not points:
                break

            scanned += len(points)
            for point in points:
                payload = dict(point.payload or {})
                text = payload.get("text", "")
                if not isinstance(text, str) or not text.strip():
                    continue

                lexical = _lexical_score(query_text, text)
                if lexical < min_lexical_score:
                    continue

                memory_type = payload.get("memory_type", "mid_term")
                importance = float(payload.get("importance", 0.5))
                last_accessed = payload.get("last_accessed", _now_iso())
                days = _days_since(last_accessed)
                decay = compute_decay(memory_type, days)
                composite = (0.70 * lexical) + (0.20 * importance) + (0.10 * decay)

                if min_score is not None and composite < min_score:
                    continue

                payload["memory_id"] = str(point.id)
                payload["cosine_sim"] = lexical
                payload["lexical_score"] = lexical
                payload["decay_score"] = decay
                payload["composite_score"] = composite
                scored.append(payload)

            offset = next_offset
            if offset is None:
                break

        scored.sort(key=lambda x: x["composite_score"], reverse=True)
        top_results = scored[:top_k]
        if update_access:
            await self.bump_access(namespace_id, top_results)
        return top_results

    async def bump_access(
        self,
        namespace_id: str,
        records: list[dict[str, Any]],
    ) -> None:
        """Update last_accessed and increment access_count for the provided records."""
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections or not records:
            return

        client = self._qdrant()
        now = _now_iso()
        for record in records:
            memory_id = str(record.get("memory_id") or record.get("id"))
            current = int(record.get("access_count", 0))
            await client.set_payload(
                collection_name=collection,
                payload={"last_accessed": now, "access_count": current + 1},
                points=[memory_id],
            )

    async def count_short_term(
        self,
        namespace_id: str,
        project_id: str,
    ) -> int:
        """Return the number of non-archived short_term memories for a project."""
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections:
            return 0

        first_filter = FieldCondition(
            key="memory_type",
            match=MatchValue(value="short_term"),
        )
        archive_filter = FieldCondition(
            key="archived",
            match=MatchValue(value=False),
        )
        project_filter = FieldCondition(
            key="project_id",
            match=MatchValue(value=project_id),
        )
        query_filter = Filter(must=[first_filter, archive_filter, project_filter])
        client = self._qdrant()

        try:
            result = await client.count(
                collection_name=collection,
                count_filter=query_filter,
            )
        except (TypeError, AssertionError):
            # Older client variants accepted `query_filter`.
            result = await client.count(
                collection_name=collection,
                query_filter=query_filter,
            )

        return int(result.count)

    async def get_project_short_term_count(self, namespace_id: str, project_id: str) -> int:
        return await self.count_short_term(namespace_id, project_id)

    async def close(self) -> None:
        """Close the Qdrant client."""
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def delete(self, namespace_id: str, memory_id: str) -> None:
        """Delete a single memory point from the namespace collection."""
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections:
            return

        client = self._qdrant()
        await client.delete(
            collection_name=collection,
            points_selector=PointIdsList(points=[memory_id]),
        )

    async def update_payload(
        self, namespace_id: str, memory_id: str, updates: dict[str, Any]
    ) -> None:
        """Patch specific payload fields on an existing point without re-indexing."""
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections:
            return

        client = self._qdrant()
        await client.set_payload(
            collection_name=collection,
            payload=updates,
            points=[memory_id],
        )

    async def get_by_ids(
        self, namespace_id: str, memory_ids: list[str]
    ) -> list[dict[str, Any]]:
        """Fetch full payloads for a list of memory IDs.

        Returns a list of payload dicts (with "memory_id" injected), in the
        same order as *memory_ids*. Missing IDs are silently skipped.
        """
        collection = _collection_name(namespace_id)
        if collection not in self._known_collections or not memory_ids:
            return []

        client = self._qdrant()
        points = await client.retrieve(
            collection_name=collection,
            ids=memory_ids,
            with_payload=True,
            with_vectors=False,
        )

        id_to_payload: dict[str, dict[str, Any]] = {}
        for point in points:
            payload = dict(point.payload or {})
            payload["memory_id"] = str(point.id)
            id_to_payload[str(point.id)] = payload

        return [id_to_payload[mid] for mid in memory_ids if mid in id_to_payload]

    async def invalidate_query_cache(
        self,
        namespace_id: str,
        project_id: str | None = None,
    ) -> None:
        if self._redis is None:
            return

        patterns = [f"cortex:{namespace_id}:query:*"]
        if project_id:
            patterns = [
                f"cortex:{namespace_id}:query:{project_id}:*",
                f"cortex:{namespace_id}:query:_all:*",
            ]

        for pattern in patterns:
            cursor = 0
            while True:
                cursor, keys = await self._redis.scan(cursor=cursor, match=pattern, count=100)
                if keys:
                    await self._redis.delete(*keys)
                if cursor == 0:
                    break

    async def flag_conflict(
        self,
        namespace_id: str,
        memory_id: str,
        conflict_entry: dict[str, Any],
    ) -> None:
        records = await self.get_by_ids(namespace_id, [memory_id])
        current_flags = list(records[0].get("conflict_flags", [])) if records else []
        conflict_id = conflict_entry.get("conflicting_id")
        replaced = False
        for idx, existing in enumerate(current_flags):
            if isinstance(existing, dict) and existing.get("conflicting_id") == conflict_id:
                current_flags[idx] = conflict_entry
                replaced = True
                break
        if not replaced:
            current_flags.append(conflict_entry)
        await self.update_payload(namespace_id, memory_id, {"conflict_flags": current_flags})
