import pytest

pytest.importorskip("fastapi")

from api.db.postgres import UsageEvent


@pytest.mark.asyncio
async def test_usage_endpoint_returns_paginated_data(async_client, async_db_session):
    session_factory, _ = async_db_session
    async with session_factory() as session:
        session.add(
            UsageEvent(
                id="u1",
                namespace_id="ns-test",
                agent_id="a1",
                project_id="proj-1",
                event_type="memory.query",
                units=3,
                metadata_json={"cached": True},
            )
        )
        await session.commit()

    response = await async_client.get("/v1/usage", params={"limit": 10})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    assert any(item["id"] == "u1" for item in body["items"])
