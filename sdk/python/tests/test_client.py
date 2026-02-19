import pytest
import respx
from cortexhub.client import CortexHubClient
from cortexhub.errors import AuthenticationError
from httpx import Response


@respx.mock
def test_health_call():
    client = CortexHubClient("http://localhost:8000", api_key="k")
    route = respx.get("http://localhost:8000/v1/health").mock(
        return_value=Response(200, json={"status": "ok"})
    )

    response = client.health()
    assert route.called
    assert response["status"] == "ok"


@respx.mock
def test_auth_error_mapping():
    client = CortexHubClient("http://localhost:8000", api_key="bad")
    respx.get("http://localhost:8000/v1/health").mock(
        return_value=Response(401, json={"error": {"message": "unauthorized", "details": {}}})
    )

    with pytest.raises(AuthenticationError):
        client.health()


@respx.mock
def test_bulk_store_chunks_large_payload():
    client = CortexHubClient("http://localhost:8000", api_key="k")
    calls = []

    def _handler(request):
        calls.append(request)
        request.read()
        return Response(201, json={"stored": 100, "failed": 0, "memory_ids": ["a"]})

    respx.post("http://localhost:8000/v1/memory/bulk-store").mock(side_effect=_handler)
    memories = [{"text": f"t{i}"} for i in range(250)]
    response = client.bulk_store(memories=memories, agent_id="a", project_id="p")

    assert len(calls) == 3
    assert response.failed == 0
