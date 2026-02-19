import pytest

from api.config import settings
from api.services.vector_store import VectorStoreService


class DummyEmbedding:
    async def embed(self, text):
        return [0.0] * settings.VECTOR_SIZE


class DummyRedis:
    def __init__(self):
        self.patterns = []
        self.deleted = []

    async def scan(self, cursor, match, count):
        self.patterns.append(match)
        if match.endswith("proj-1:*"):
            return 0, ["k1"]
        if match.endswith("_all:*"):
            return 0, ["k2"]
        return 0, ["k3"]

    async def delete(self, *keys):
        self.deleted.extend(keys)


class StubVectorStore(VectorStoreService):
    def __init__(self):
        super().__init__(settings, DummyEmbedding())
        self.updated = None

    async def get_by_ids(self, namespace_id, memory_ids):
        return [{"memory_id": memory_ids[0], "conflict_flags": [{"conflicting_id": "x"}]}]

    async def update_payload(self, namespace_id, memory_id, updates):
        self.updated = updates


@pytest.mark.asyncio
async def test_invalidate_query_cache_scans_project_and_all_scope():
    redis = DummyRedis()
    service = VectorStoreService(settings, DummyEmbedding(), redis)
    await service.invalidate_query_cache("ns-1", "proj-1")
    assert "cortex:ns-1:query:proj-1:*" in redis.patterns
    assert "cortex:ns-1:query:_all:*" in redis.patterns
    assert redis.deleted == ["k1", "k2"]


@pytest.mark.asyncio
async def test_flag_conflict_replaces_existing_conflicting_id():
    service = StubVectorStore()
    await service.flag_conflict(
        "ns-1",
        "m1",
        {"conflicting_id": "x", "confidence": 0.9},
    )
    flags = service.updated["conflict_flags"]
    assert len(flags) == 1
    assert flags[0]["confidence"] == 0.9
