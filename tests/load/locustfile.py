from __future__ import annotations

import uuid

from locust import HttpUser, between, task


class StoreMemoryUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task
    def store_memory(self):
        payload = {
            "text": f"load-store-{uuid.uuid4()}",
            "agent_id": "load-agent",
            "project_id": "load-project",
        }
        self.client.post("/v1/memory/store", json=payload)


class QueryMemoryUser(HttpUser):
    wait_time = between(0.1, 0.4)

    @task
    def query_memory(self):
        payload = {
            "query": "load",
            "agent_id": "load-agent",
            "project_id": "load-project",
            "top_k": 10,
        }
        self.client.post("/v1/memory/query", json=payload)


class MixedWorkloadUser(HttpUser):
    wait_time = between(0.1, 0.4)

    @task(70)
    def mixed_store(self):
        self.client.post(
            "/v1/memory/store",
            json={
                "text": f"mixed-{uuid.uuid4()}",
                "agent_id": "mixed-agent",
                "project_id": "mixed-project",
            },
        )

    @task(25)
    def mixed_query(self):
        self.client.post(
            "/v1/memory/query",
            json={
                "query": "mixed",
                "agent_id": "mixed-agent",
                "project_id": "mixed-project",
                "top_k": 10,
            },
        )

    @task(5)
    def mixed_delete(self):
        # Deletes require memory_id; in load baseline this is a noop for endpoint pressure.
        self.client.delete("/v1/memory/non-existent")
