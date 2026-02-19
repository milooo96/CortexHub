import pytest

pytest.importorskip("fastapi")


@pytest.mark.asyncio
async def test_projects_and_agents_crud_flow(async_client):
    project_resp = await async_client.post(
        "/v1/projects",
        json={"name": "core", "conflict_strategy": "LATEST_WINS"},
    )
    assert project_resp.status_code == 201
    project_id = project_resp.json()["id"]

    list_projects = await async_client.get("/v1/projects")
    assert list_projects.status_code == 200
    projects_body = list_projects.json()
    assert projects_body["total"] >= 1
    assert len(projects_body["items"]) >= 1

    agent_resp = await async_client.post(
        "/v1/agents",
        json={"name": "planner", "project_id": project_id},
    )
    assert agent_resp.status_code == 201
    agent_id = agent_resp.json()["id"]

    update_agent = await async_client.patch(
        f"/v1/agents/{agent_id}",
        json={"framework": "langchain"},
    )
    assert update_agent.status_code == 200
    assert update_agent.json()["framework"] == "langchain"

    delete_agent = await async_client.delete(f"/v1/agents/{agent_id}")
    assert delete_agent.status_code == 204
