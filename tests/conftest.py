from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import pytest

from api.db.postgres import Base, Project, get_db
from api.dependencies import (
    get_embedding_service,
    get_graph_store,
    get_namespace_id,
    get_redis,
    get_summarizer,
    get_vector_store,
)


class DummyEmbedding:
    async def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


class DummySummarizer:
    async def summarize(self, texts, level: str = "brief", target_tokens: int | None = None):
        return "summary:" + (texts[0] if texts else "")


class DummyGraphStore:
    async def create_memory_node(self, namespace_id, memory_id, summary):
        return None

    async def get_related(self, namespace_id, memory_ids):
        return {mid: {"entities": [], "relations": []} for mid in memory_ids}


class DummyRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def scan(self, cursor, match, count):
        prefix = match.rstrip("*")
        return 0, [key for key in self.store if key.startswith(prefix)]

    async def delete(self, *keys):
        for key in keys:
            self.store.pop(key, None)

    async def ping(self):
        return True


class DummyVectorStore:
    def __init__(self):
        self.records: dict[str, dict[str, Any]] = {}

    async def store(
        self,
        namespace_id,
        agent_id,
        project_id,
        text,
        memory_type,
        importance,
        tags,
        metadata,
        embedding=None,
    ):
        for record in self.records.values():
            if record["text"] == text and record["namespace_id"] == namespace_id:
                return {"memory_id": record["memory_id"], "status": "duplicate"}

        memory_id = str(uuid.uuid4())
        self.records[memory_id] = {
            "memory_id": memory_id,
            "namespace_id": namespace_id,
            "project_id": project_id,
            "text": text,
            "memory_type": memory_type,
            "importance": importance,
            "decay_score": 1.0,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "tags": tags,
            "conflict_flags": [],
            "archived": False,
            "access_count": 0,
        }
        return {"memory_id": memory_id, "status": "stored"}

    async def query(
        self,
        namespace_id,
        query_embedding,
        top_k=10,
        project_id=None,
        memory_types=None,
        min_score=None,
        update_access=True,
    ):
        items = []
        for record in self.records.values():
            if record["namespace_id"] != namespace_id:
                continue
            if project_id is not None and record["project_id"] != project_id:
                continue
            if memory_types and record["memory_type"] not in memory_types:
                continue

            entry = {
                **record,
                "cosine_sim": 0.9,
                "composite_score": 0.9,
            }
            if min_score is not None and entry["composite_score"] < min_score:
                continue
            items.append(entry)

        if update_access:
            await self.bump_access(namespace_id, items)
        return items[:top_k]

    async def bump_access(self, namespace_id, records):
        for record in records:
            current = self.records.get(record["memory_id"])
            if current is not None:
                current["access_count"] += 1

    async def get_by_ids(self, namespace_id, memory_ids):
        return [
            self.records[mid]
            for mid in memory_ids
            if mid in self.records and self.records[mid]["namespace_id"] == namespace_id
        ]

    async def update_payload(self, namespace_id, memory_id, updates):
        if memory_id in self.records:
            self.records[memory_id].update(updates)

    async def delete(self, namespace_id, memory_id):
        record = self.records.get(memory_id)
        if record and record["namespace_id"] == namespace_id:
            self.records.pop(memory_id, None)

    async def get_project_short_term_count(self, namespace_id, project_id):
        return sum(
            1
            for record in self.records.values()
            if record["namespace_id"] == namespace_id
            and record["project_id"] == project_id
            and record["memory_type"] == "short_term"
            and not record.get("archived", False)
        )

    async def invalidate_query_cache(self, namespace_id, project_id=None):
        return None


@pytest.fixture
def dummy_embedding() -> DummyEmbedding:
    return DummyEmbedding()


@pytest.fixture
def dummy_vector_store() -> DummyVectorStore:
    return DummyVectorStore()


@pytest.fixture
def dummy_graph_store() -> DummyGraphStore:
    return DummyGraphStore()


@pytest.fixture
def dummy_redis() -> DummyRedis:
    return DummyRedis()


@pytest.fixture
def dummy_summarizer() -> DummySummarizer:
    return DummySummarizer()


@pytest.fixture
async def async_db_session():
    pytest.importorskip("aiosqlite")
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        session.add(
            Project(
                id="proj-1",
                namespace_id="ns-test",
                name="project-1",
                conflict_strategy="KEEP_BOTH",
            )
        )
        await session.commit()

    async def _override_db():
        async with session_factory() as session:
            yield session

    yield session_factory, _override_db
    await engine.dispose()


@pytest.fixture
def app_with_overrides(
    async_db_session,
    dummy_embedding,
    dummy_vector_store,
    dummy_graph_store,
    dummy_redis,
    dummy_summarizer,
):
    pytest.importorskip("fastapi")
    from fastapi import FastAPI

    from api.routers import (
        agents as agents_router,
    )
    from api.routers import (
        audit as audit_router,
    )
    from api.routers import (
        auth as auth_router,
    )
    from api.routers import (
        graph as graph_router,
    )
    from api.routers import (
        memory as memory_router,
    )
    from api.routers import (
        projects as projects_router,
    )
    from api.routers import (
        summarize as summarize_router,
    )
    from api.routers import (
        usage as usage_router,
    )

    _, override_db = async_db_session

    app = FastAPI()
    app.include_router(memory_router.router, prefix="/v1")
    app.include_router(agents_router.router, prefix="/v1")
    app.include_router(projects_router.router, prefix="/v1")
    app.include_router(audit_router.router, prefix="/v1")
    app.include_router(summarize_router.router, prefix="/v1")
    app.include_router(graph_router.router, prefix="/v1")
    app.include_router(auth_router.router, prefix="/v1")
    app.include_router(usage_router.router, prefix="/v1")

    async def override_namespace_id() -> str:
        return "ns-test"

    app.dependency_overrides[get_namespace_id] = override_namespace_id
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_embedding_service] = lambda: dummy_embedding
    app.dependency_overrides[get_vector_store] = lambda: dummy_vector_store
    app.dependency_overrides[get_graph_store] = lambda: dummy_graph_store
    app.dependency_overrides[get_redis] = lambda: dummy_redis
    app.dependency_overrides[get_summarizer] = lambda: dummy_summarizer

    return app


@pytest.fixture
async def async_client(app_with_overrides):
    pytest.importorskip("fastapi")
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app_with_overrides), base_url="http://test") as client:
        yield client
