import pytest

from api.config import settings
from api.services.vector_store import VectorStoreService, deterministic_memory_id


class DummyEmbedding:
    async def embed(self, text):
        return [0.0] * settings.VECTOR_SIZE


class DummyClient:
    def __init__(self):
        self.set_payload_calls = []
        self.collections = {"dev-namespace_memories"}

    async def retrieve(self, collection_name, ids, **kwargs):
        return []

    async def set_payload(self, collection_name, payload, points):
        self.set_payload_calls.append((collection_name, payload, points))

    async def count(self, collection_name, **kwargs):
        class Result:
            count = 7

        return Result()

    async def close(self):
        pass


class DummyPoint:
    def __init__(self, pid: str, score: float, payload: dict):
        self.id = pid
        self.score = score
        self.payload = payload


class QueryPointsOnlyClient(DummyClient):
    def __init__(self):
        super().__init__()
        self.query_calls = 0

    async def query_points(self, **kwargs):
        self.query_calls += 1
        return type(
            "QueryResponse",
            (),
            {
                "points": [
                    DummyPoint(
                        "m1",
                        0.8,
                        {
                            "memory_type": "short_term",
                            "importance": 0.7,
                            "last_accessed": "2026-02-19T00:00:00+00:00",
                            "access_count": 0,
                        },
                    ),
                    DummyPoint(
                        "m2",
                        0.4,
                        {
                            "memory_type": "short_term",
                            "importance": 0.3,
                            "last_accessed": "2026-02-19T00:00:00+00:00",
                            "access_count": 0,
                        },
                    ),
                ]
            },
        )()


class SearchOnlyClient(DummyClient):
    def __init__(self):
        super().__init__()
        self.search_calls = 0

    async def search(self, **kwargs):
        self.search_calls += 1
        return [
            DummyPoint(
                "m3",
                0.9,
                {
                    "memory_type": "short_term",
                    "importance": 0.5,
                    "last_accessed": "2026-02-19T00:00:00+00:00",
                    "access_count": 0,
                },
            )
        ]


class ScrollLexicalClient(DummyClient):
    def __init__(self):
        super().__init__()
        self.scroll_calls = 0

    async def scroll(self, **kwargs):
        self.scroll_calls += 1
        return (
            [
                DummyPoint(
                    "m1",
                    0.0,
                    {
                        "text": (
                            "During setup and prep, tool X-15 is used to make the "
                            "first panel cuts along the marked guide."
                        ),
                        "memory_type": "long_term",
                        "importance": 0.8,
                        "last_accessed": "2026-02-19T00:00:00+00:00",
                        "access_count": 0,
                    },
                ),
                DummyPoint(
                    "m2",
                    0.0,
                    {
                        "text": "Unrelated material about anatomy.",
                        "memory_type": "long_term",
                        "importance": 0.5,
                        "last_accessed": "2026-02-19T00:00:00+00:00",
                        "access_count": 0,
                    },
                ),
            ],
            None,
        )


class LegacyScrollLexicalClient(ScrollLexicalClient):
    async def scroll(self, **kwargs):
        if "scroll_filter" in kwargs:
            raise TypeError("legacy signature")
        return await super().scroll(**kwargs)


class CountFilterOnlyClient(DummyClient):
    async def count(self, collection_name, **kwargs):
        if "count_filter" not in kwargs:
            raise AssertionError("count_filter required")
        return await super().count(collection_name, **kwargs)


@pytest.mark.asyncio
async def test_deterministic_memory_id_is_stable():
    first = deterministic_memory_id("same text")
    second = deterministic_memory_id("same text")
    assert first == second


@pytest.mark.asyncio
async def test_bump_access_updates_access_count():
    service = VectorStoreService(settings, DummyEmbedding())
    client = DummyClient()
    service._client = client
    service._known_collections.add("dev-namespace_memories")
    records = [{"memory_id": "m1", "access_count": 2}]
    await service.bump_access("dev-namespace", records)
    assert client.set_payload_calls[0][1]["access_count"] == 3


@pytest.mark.asyncio
async def test_count_short_term_returns_zero_when_collection_missing():
    service = VectorStoreService(settings, DummyEmbedding())
    service._client = DummyClient()
    # Known collections does not include target, so count should be zero.
    count = await service.count_short_term("missing-namespace", "proj")
    assert count == 0


@pytest.mark.asyncio
async def test_query_prefers_query_points_and_normalizes_results():
    service = VectorStoreService(settings, DummyEmbedding())
    client = QueryPointsOnlyClient()
    service._client = client
    service._known_collections.add("dev-namespace_memories")

    results = await service.query(
        "dev-namespace",
        query_embedding=[0.1, 0.2, 0.3],
        top_k=2,
        update_access=False,
    )

    assert client.query_calls == 1
    assert len(results) == 2
    assert results[0]["memory_id"] == "m1"
    assert results[0]["composite_score"] >= results[1]["composite_score"]


@pytest.mark.asyncio
async def test_query_falls_back_to_search_when_query_points_missing():
    service = VectorStoreService(settings, DummyEmbedding())
    client = SearchOnlyClient()
    service._client = client
    service._known_collections.add("dev-namespace_memories")

    results = await service.query(
        "dev-namespace",
        query_embedding=[0.1, 0.2, 0.3],
        top_k=1,
        update_access=False,
    )

    assert client.search_calls == 1
    assert len(results) == 1
    assert results[0]["memory_id"] == "m3"


@pytest.mark.asyncio
async def test_query_raises_when_client_has_no_query_method():
    service = VectorStoreService(settings, DummyEmbedding())
    service._client = DummyClient()
    service._known_collections.add("dev-namespace_memories")

    with pytest.raises(RuntimeError, match="query_points"):
        await service.query(
            "dev-namespace",
            query_embedding=[0.1, 0.2, 0.3],
            top_k=1,
            update_access=False,
        )


@pytest.mark.asyncio
async def test_count_short_term_supports_count_filter_signature():
    service = VectorStoreService(settings, DummyEmbedding())
    service._client = CountFilterOnlyClient()
    service._known_collections.add("dev-namespace_memories")
    count = await service.count_short_term("dev-namespace", "proj")
    assert count == 7


@pytest.mark.asyncio
async def test_query_lexical_returns_exact_phrase_hits():
    service = VectorStoreService(settings, DummyEmbedding())
    client = ScrollLexicalClient()
    service._client = client
    service._known_collections.add("dev-namespace_memories")

    results = await service.query_lexical(
        "dev-namespace",
        query_text=(
            "During setup prep tool X-15 first panel cuts marked guide"
        ),
        top_k=5,
        update_access=False,
    )

    assert client.scroll_calls == 1
    assert len(results) == 1
    assert results[0]["memory_id"] == "m1"
    assert results[0]["lexical_score"] >= 0.8


@pytest.mark.asyncio
async def test_query_lexical_supports_legacy_query_filter_signature():
    service = VectorStoreService(settings, DummyEmbedding())
    client = LegacyScrollLexicalClient()
    service._client = client
    service._known_collections.add("dev-namespace_memories")

    results = await service.query_lexical(
        "dev-namespace",
        query_text="tool X-15 first panel cuts",
        top_k=3,
        update_access=False,
    )

    assert len(results) == 1
    assert results[0]["memory_id"] == "m1"
