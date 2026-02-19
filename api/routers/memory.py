"""
Memory CRUD endpoints for CortexHub API.

Endpoints:
- POST /v1/memory/store        → StoreMemoryResponse (201)
- POST /v1/memory/bulk-store   → BulkStoreResponse   (201)
- POST /v1/memory/query        → QueryMemoryResponse  (200)
- PATCH /v1/memory/{memory_id} → StatusResponse       (200)
- DELETE /v1/memory/{memory_id}→ DeleteMemoryResponse (200)
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy import delete, select

from api.config import settings
from api.db.postgres import AuditLog, Project, get_db
from api.dependencies import (
    get_embedding_service,
    get_graph_store,
    get_namespace_id,
    get_redis,
    get_summarizer,
    get_vector_store,
)
from api.models import (
    BulkStoreRequest,
    BulkStoreResponse,
    DeleteMemoryResponse,
    GraphRef,
    MemoryChunk,
    QueryMemoryRequest,
    QueryMemoryResponse,
    StoreMemoryRequest,
    StoreMemoryResponse,
    UpdateMemoryRequest,
)
from api.services.vector_store import VectorStoreService
from workers.tasks.conflict_scan import run_conflict_scan
from workers.tasks.summarize_async import run_summarize

router = APIRouter(tags=["memory"])
logger = logging.getLogger(__name__)

QUERY_CACHE_TTL = 60
QUERY_CACHE_PREFIX = "cortex"

_LEXICAL_QUERY_MIN_LEN = 80
_LEXICAL_MIN_ACCEPT = 0.45


def _build_cache_key(namespace_id: str, body: QueryMemoryRequest) -> str:
    project_scope = body.project_id or "_all"
    types = ",".join(
        sorted(mt.value for mt in (body.memory_types or []))
    )
    payload = "|".join(
        [
            namespace_id,
            body.agent_id,
            str(body.project_id or ""),
            body.query,
            str(body.top_k),
            types,
            str(body.min_score or ""),
            str(body.max_tokens or ""),
            str(body.summarize),
        ]
    )
    fingerprint = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"{QUERY_CACHE_PREFIX}:{namespace_id}:query:{project_scope}:{fingerprint}"


def _normalize_for_lexical(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _lexical_score(query: str, text: str) -> float:
    qn = _normalize_for_lexical(query)
    tn = _normalize_for_lexical(text)
    if not qn or not tn:
        return 0.0

    score = 0.0
    if len(qn) >= 20 and qn in tn:
        score = 1.0

    tokens = [t for t in qn.split(" ") if len(t) >= 4]
    if tokens:
        unique = set(tokens)
        hits = sum(1 for tok in unique if tok in tn)
        score = max(score, hits / max(len(unique), 1))
    return min(score, 1.0)


def _should_try_lexical_fallback(query: str, results: list[dict[str, Any]]) -> bool:
    if not query.strip():
        return False
    if not results:
        return True

    if len(query) < _LEXICAL_QUERY_MIN_LEN and '"' not in query and "'" not in query:
        return False

    best_match = max(_lexical_score(query, r.get("text", "")) for r in results)
    return best_match < _LEXICAL_MIN_ACCEPT


async def _get_cached_response(redis: Redis | None, key: str) -> dict[str, Any] | None:
    if redis is None:
        return None
    raw = await redis.get(key)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def _cache_response(
    redis: Redis | None, key: str, response: QueryMemoryResponse
) -> None:
    if redis is None:
        return
    payload = response.model_dump()
    await redis.set(key, json.dumps(payload), ex=QUERY_CACHE_TTL)


async def _write_audit(
    db,
    namespace_id: str,
    agent_id: str | None,
    action: str,
    resource_id: str,
    metadata: dict[str, Any],
) -> str | None:
    try:
        entry = AuditLog(
            id=str(uuid.uuid4()),
            namespace_id=namespace_id,
            agent_id=agent_id,
            action=action,
            resource_id=resource_id,
            metadata_json=metadata,
            ts=datetime.now(timezone.utc),
        )
        db.add(entry)
        await db.commit()
        return entry.id
    except Exception:
        await db.rollback()
        return None


async def _get_project_conflict_strategy(
    db, namespace_id: str, project_id: str
) -> str:
    stmt = select(Project.conflict_strategy).where(
        Project.id == project_id,
        Project.namespace_id == namespace_id,
    )
    result = await db.execute(stmt)
    strategy = result.scalar_one_or_none()
    if strategy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found or not accessible.",
        )
    return strategy


async def _maybe_trigger_summarization(
    namespace_id: str,
    project_id: str,
    agent_id: str,
    vector_store: VectorStoreService,
    memory_type: str,
) -> None:
    if memory_type != "short_term":
        return
    count = await vector_store.get_project_short_term_count(namespace_id, project_id)
    if count >= settings.SUMMARIZE_TRIGGER_COUNT:
        try:
            run_summarize.delay(namespace_id, project_id, agent_id)
        except Exception:
            logger.warning(
                "Failed to dispatch summarization task namespace=%s project=%s",
                namespace_id,
                project_id,
                exc_info=True,
            )


async def _rollback_bulk(
    namespace_id: str,
    vector_store: VectorStoreService,
    db,
    memory_ids: list[str],
    audit_ids: list[str],
) -> None:
    for mid in memory_ids:
        try:
            await vector_store.delete(namespace_id=namespace_id, memory_id=mid)
        except Exception:
            pass
    if audit_ids:
        await db.execute(delete(AuditLog).where(AuditLog.id.in_(audit_ids)))
        await db.commit()


def _dispatch_conflict_scan(
    namespace_id: str,
    memory_id: str,
    agent_id: str,
    memory_text: str,
    memory_embedding: list[float],
    conflict_strategy: str,
) -> None:
    try:
        run_conflict_scan.delay(
            namespace_id=namespace_id,
            memory_id=memory_id,
            memory_text=memory_text,
            memory_embedding=memory_embedding,
            conflict_strategy=conflict_strategy,
        )
    except Exception:
        logger.warning(
            "failed to enqueue conflict scan namespace=%s memory_id=%s",
            namespace_id,
            memory_id,
            exc_info=True,
        )


@router.post(
    "/memory/store",
    response_model=StoreMemoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def store_memory(
    body: StoreMemoryRequest,
    _request: Request,
    namespace_id: str = Depends(get_namespace_id),
    embedding_service=Depends(get_embedding_service),
    vector_store=Depends(get_vector_store),
    graph_store=Depends(get_graph_store),
    db=Depends(get_db),
    redis: Redis | None = Depends(get_redis),
) -> StoreMemoryResponse:
    project_strategy = await _get_project_conflict_strategy(
        db, namespace_id, body.project_id
    )

    embedding = await embedding_service.embed(body.text)
    store_result = await vector_store.store(
        namespace_id=namespace_id,
        agent_id=body.agent_id,
        project_id=body.project_id,
        text=body.text,
        memory_type=body.memory_type.value,
        importance=body.importance,
        tags=body.tags or [],
        metadata=body.metadata or {},
        embedding=embedding,
    )
    memory_id = store_result["memory_id"]
    status_label = store_result.get("status", "stored")

    if status_label == "stored":
        summary_text = body.text[:512]
        try:
            await graph_store.create_memory_node(
                namespace_id=namespace_id,
                memory_id=memory_id,
                summary=summary_text,
            )
        except Exception:
            logger.warning(
                "graph node creation failed namespace=%s memory_id=%s",
                namespace_id,
                memory_id,
                exc_info=True,
            )

        await _maybe_trigger_summarization(
            namespace_id,
            body.project_id,
            body.agent_id,
            vector_store,
            body.memory_type.value,
        )

        _dispatch_conflict_scan(
            namespace_id=namespace_id,
            memory_id=memory_id,
            agent_id=body.agent_id,
            memory_text=body.text,
            memory_embedding=embedding,
            conflict_strategy=project_strategy,
        )

    await _write_audit(
        db,
        namespace_id,
        body.agent_id,
        "memory.store",
        memory_id,
        {
            "memory_type": body.memory_type.value,
            "importance": body.importance,
            "tags": body.tags or [],
            "status": status_label,
        },
    )
    await vector_store.invalidate_query_cache(namespace_id, body.project_id)

    return StoreMemoryResponse(
        memory_id=memory_id,
        status=status_label,
        conflict_detected=False,
        conflict_ids=[],
    )


@router.post(
    "/memory/bulk-store",
    response_model=BulkStoreResponse,
    status_code=status.HTTP_201_CREATED,
)
async def bulk_store_memory(
    body: BulkStoreRequest,
    _request: Request,
    namespace_id: str = Depends(get_namespace_id),
    embedding_service=Depends(get_embedding_service),
    vector_store=Depends(get_vector_store),
    graph_store=Depends(get_graph_store),
    db=Depends(get_db),
    redis: Redis | None = Depends(get_redis),
) -> BulkStoreResponse:
    stored = 0
    memory_ids: list[str] = []
    audit_ids: list[str] = []
    inserted_ids: list[str] = []

    project_strategy = await _get_project_conflict_strategy(
        db, namespace_id, body.project_id
    )

    for item in body.memories:
        try:
            embedding = await embedding_service.embed(item.text)
            result = await vector_store.store(
                namespace_id=namespace_id,
                agent_id=body.agent_id,
                project_id=body.project_id,
                text=item.text,
                memory_type=item.memory_type.value,
                importance=item.importance,
                tags=item.tags or [],
                metadata=item.metadata or {},
                embedding=embedding,
            )
        except Exception:
            await _rollback_bulk(
                namespace_id,
                vector_store,
                db,
                inserted_ids,
                audit_ids,
            )
            failed = len(body.memories) - stored
            await vector_store.invalidate_query_cache(namespace_id, body.project_id)
            return BulkStoreResponse(
                stored=stored,
                failed=failed,
                memory_ids=memory_ids,
            )

        memory_id = result["memory_id"]
        stored += 1
        memory_ids.append(memory_id)
        if result.get("status") == "stored":
            inserted_ids.append(memory_id)

        audit_id = await _write_audit(
            db,
            namespace_id,
            body.agent_id,
            "memory.bulk_store",
            memory_id,
            {"index": stored - 1},
        )
        if audit_id:
            audit_ids.append(audit_id)

        if result.get("status") == "stored":
            await graph_store.create_memory_node(
                namespace_id=namespace_id,
                memory_id=memory_id,
                summary=item.text[:256],
            )
            _dispatch_conflict_scan(
                namespace_id=namespace_id,
                memory_id=memory_id,
                agent_id=body.agent_id,
                memory_text=item.text,
                memory_embedding=embedding,
                conflict_strategy=project_strategy,
            )
            await _maybe_trigger_summarization(
                namespace_id,
                body.project_id,
                body.agent_id,
                vector_store,
                item.memory_type.value,
            )

    await vector_store.invalidate_query_cache(namespace_id, body.project_id)
    return BulkStoreResponse(
        stored=stored,
        failed=0,
        memory_ids=memory_ids,
    )


@router.post(
    "/memory/query",
    response_model=QueryMemoryResponse,
    status_code=status.HTTP_200_OK,
)
async def query_memory(
    body: QueryMemoryRequest,
    _request: Request,
    namespace_id: str = Depends(get_namespace_id),
    embedding_service=Depends(get_embedding_service),
    vector_store=Depends(get_vector_store),
    graph_store=Depends(get_graph_store),
    summarizer=Depends(get_summarizer),
    db=Depends(get_db),
    redis: Redis | None = Depends(get_redis),
) -> QueryMemoryResponse:
    cache_key = _build_cache_key(namespace_id, body)
    cached = await _get_cached_response(redis, cache_key)
    if cached:
        ids = [item["memory_id"] for item in cached.get("results", [])]
        if ids:
            meta_records = await vector_store.get_by_ids(namespace_id, ids)
            await vector_store.bump_access(namespace_id, meta_records)
        await _write_audit(
            db,
            namespace_id,
            body.agent_id,
            "memory.query",
            body.query[:128],
            {
                "top_k": body.top_k,
                "results_returned": len(cached.get("results", [])),
                "summarize": body.summarize,
                "cached": True,
            },
        )
        return QueryMemoryResponse(**cached)

    query_embedding = await embedding_service.embed(body.query)
    memory_type_filters = (
        [mt.value for mt in body.memory_types] if body.memory_types else None
    )

    raw_results = await vector_store.query(
        namespace_id=namespace_id,
        query_embedding=query_embedding,
        top_k=body.top_k,
        project_id=body.project_id,
        memory_types=memory_type_filters,
        min_score=body.min_score,
    )
    if hasattr(vector_store, "query_lexical") and _should_try_lexical_fallback(
        body.query, raw_results
    ):
        lexical_results = await vector_store.query_lexical(
            namespace_id=namespace_id,
            query_text=body.query,
            top_k=min(max(body.top_k * 2, 20), 50),
            project_id=body.project_id,
            memory_types=memory_type_filters,
            min_score=body.min_score,
            update_access=False,
        )
        if lexical_results:
            seen_ids = {str(item.get("memory_id")) for item in raw_results}
            appended: list[dict[str, Any]] = []
            for item in lexical_results:
                item_id = str(item.get("memory_id"))
                if item_id and item_id not in seen_ids:
                    raw_results.append(item)
                    appended.append(item)
                    seen_ids.add(item_id)

            raw_results.sort(key=lambda x: float(x.get("composite_score", 0.0)), reverse=True)
            raw_results = raw_results[: body.top_k]
            if appended and hasattr(vector_store, "bump_access"):
                await vector_store.bump_access(namespace_id, appended)

    chunks: list[MemoryChunk] = []
    for r in raw_results:
        chunk = MemoryChunk(
            memory_id=r.get("memory_id", ""),
            text=r.get("text", ""),
            score=float(r.get("cosine_sim", 0.0)),
            memory_type=r.get("memory_type", "short_term"),
            importance=float(r.get("importance", 0.5)),
            decay_score=float(r.get("decay_score", 1.0)),
            created_at=r.get("created_at", datetime.now(timezone.utc).isoformat()),
            tags=r.get("tags", []),
            conflict_flags=r.get("conflict_flags", []),
            graph_refs=GraphRef(),
        )
        chunks.append(chunk)

    if chunks:
        try:
            memory_ids = [chunk.memory_id for chunk in chunks]
            related_map = await graph_store.get_related(namespace_id, memory_ids)
            for chunk in chunks:
                related = related_map.get(chunk.memory_id) or {}
                chunk.graph_refs = GraphRef(**related)
        except Exception:
            for chunk in chunks:
                chunk.graph_refs = GraphRef()

    if body.max_tokens is not None:
        filtered: list[MemoryChunk] = []
        token_total = 0
        for chunk in chunks:
            tokens = max(1, len(chunk.text) // 4)
            if token_total + tokens > body.max_tokens:
                break
            filtered.append(chunk)
            token_total += tokens
        chunks = filtered

    summary_text: str | None = None
    if body.summarize and chunks:
        top_texts = [chunk.text for chunk in chunks[:10]]
        try:
            summary_text = await summarizer.summarize(
                texts=top_texts,
                level="brief",
                target_tokens=body.max_tokens,
            )
        except Exception:
            summary_text = None

    total_tokens = sum(max(1, len(chunk.text) // 4) for chunk in chunks)

    response = QueryMemoryResponse(
        results=chunks,
        summary=summary_text,
        total_tokens=total_tokens,
    )

    await _cache_response(redis, cache_key, response)
    await _write_audit(
        db,
        namespace_id,
        body.agent_id,
        "memory.query",
        body.query[:128],
        {
            "top_k": body.top_k,
            "results_returned": len(chunks),
            "summarize": body.summarize,
        },
    )

    return response


@router.patch(
    "/memory/{memory_id}",
    status_code=status.HTTP_200_OK,
)
async def update_memory(
    memory_id: str,
    body: UpdateMemoryRequest,
    _request: Request,
    namespace_id: str = Depends(get_namespace_id),
    vector_store=Depends(get_vector_store),
    db=Depends(get_db),
    redis: Redis | None = Depends(get_redis),
) -> dict[str, str]:
    updates: dict[str, Any] = {}
    if body.importance is not None:
        updates["importance"] = body.importance
    if body.tags is not None:
        updates["tags"] = body.tags
    if body.metadata is not None:
        updates["metadata"] = body.metadata

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No updatable fields provided.",
        )

    await vector_store.update_payload(namespace_id, memory_id, updates)
    await vector_store.invalidate_query_cache(namespace_id, None)
    await _write_audit(
        db,
        namespace_id,
        None,
        "memory.update",
        memory_id,
        {"updates": list(updates.keys())},
    )

    return {"status": "updated", "memory_id": memory_id}


@router.delete(
    "/memory/{memory_id}",
    response_model=DeleteMemoryResponse,
    status_code=status.HTTP_200_OK,
)
async def delete_memory(
    memory_id: str,
    _request: Request,
    namespace_id: str = Depends(get_namespace_id),
    vector_store=Depends(get_vector_store),
    db=Depends(get_db),
    redis: Redis | None = Depends(get_redis),
) -> DeleteMemoryResponse:
    await vector_store.delete(namespace_id=namespace_id, memory_id=memory_id)
    await vector_store.invalidate_query_cache(namespace_id, None)
    await _write_audit(
        db,
        namespace_id,
        None,
        "memory.delete",
        memory_id,
        {},
    )
    return DeleteMemoryResponse(status="deleted", archived=False)
