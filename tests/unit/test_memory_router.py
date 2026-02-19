import pytest

pytest.importorskip("fastapi")

from api.models import QueryMemoryRequest
from api.routers.memory import _build_cache_key, _lexical_score, _should_try_lexical_fallback


def test_cache_key_includes_namespace_and_project_scope():
    key = _build_cache_key(
        "ns-1",
        QueryMemoryRequest(query="hello", agent_id="a1", project_id="proj-1"),
    )
    assert key.startswith("cortex:ns-1:query:proj-1:")


def test_cache_key_uses_all_scope_when_project_missing():
    key = _build_cache_key(
        "ns-1",
        QueryMemoryRequest(query="hello", agent_id="a1", project_id=None),
    )
    assert key.startswith("cortex:ns-1:query:_all:")


def test_lexical_score_detects_exact_phrase():
    query = "tool x 15 first panel cuts marked guide"
    text = (
        "During setup and prep, tool X-15 is used to make the first panel "
        "cuts along the marked guide."
    )
    assert _lexical_score(query, text) >= 0.9


def test_should_try_lexical_fallback_when_semantic_results_are_weak():
    query = (
        "During setup and prep which tool is used to make the first panel "
        "cuts along the marked guide"
    )
    weak_results = [{"text": "This chunk is about a different procedure."}]
    assert _should_try_lexical_fallback(query, weak_results) is True


def test_should_not_try_lexical_fallback_for_short_queries_with_results():
    query = "what is csf leak"
    results = [{"text": "CSF leak workup includes beta-2 transferrin and CT."}]
    assert _should_try_lexical_fallback(query, results) is False
