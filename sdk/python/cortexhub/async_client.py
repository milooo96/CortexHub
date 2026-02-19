from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .errors import raise_for_error
from .models import (
    ApiKeyResponse,
    BulkStoreResponse,
    PaginatedResponse,
    QueryResponse,
    StoreResponse,
)


class AsyncCortexHubClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        *,
        timeout: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self._client = httpx.AsyncClient(timeout=timeout)

    async def close(self) -> None:
        await self._client.aclose()

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if extra:
            headers.update(extra)
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"

        for attempt in range(self.max_retries):
            response = await self._client.request(
                method,
                url,
                json=json_body,
                params=params,
                headers=self._headers(headers),
            )

            if response.status_code in (429, 503) and attempt + 1 < self.max_retries:
                await asyncio.sleep(2**attempt)
                continue

            if response.status_code >= 400:
                payload = response.json() if response.content else {}
                raise_for_error(response.status_code, payload)

            if not response.content:
                return {}
            return response.json()

        payload = response.json() if response.content else {}
        raise_for_error(response.status_code, payload)

    async def health(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/health")

    async def ready(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/ready")

    async def create_api_key(self, name: str, namespace_id: str | None = None, scopes: list[str] | None = None) -> ApiKeyResponse:
        payload: dict[str, Any] = {"name": name}
        if namespace_id:
            payload["namespace_id"] = namespace_id
        if scopes:
            payload["scopes"] = scopes
        return ApiKeyResponse(**(await self._request("POST", "/v1/auth/keys", json_body=payload)))

    async def list_api_keys(self, *, limit: int = 50, cursor: str | None = None) -> PaginatedResponse:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        return PaginatedResponse(**(await self._request("GET", "/v1/auth/keys", params=params)))

    async def revoke_api_key(self, key_id: str) -> ApiKeyResponse:
        return ApiKeyResponse(**(await self._request("DELETE", f"/v1/auth/keys/{key_id}")))

    async def store(
        self,
        text: str,
        agent_id: str,
        project_id: str,
        *,
        memory_type: str = "short_term",
        importance: float = 0.5,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> StoreResponse:
        payload = {
            "text": text,
            "agent_id": agent_id,
            "project_id": project_id,
            "memory_type": memory_type,
            "importance": importance,
            "tags": tags or [],
            "metadata": metadata or {},
        }
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return StoreResponse(**(await self._request("POST", "/v1/memory/store", json_body=payload, headers=headers)))

    async def bulk_store(self, memories: list[dict[str, Any]], agent_id: str, project_id: str) -> BulkStoreResponse:
        aggregate = BulkStoreResponse(stored=0, failed=0, memory_ids=[])
        for idx in range(0, len(memories), 100):
            batch = memories[idx : idx + 100]
            payload = {
                "agent_id": agent_id,
                "project_id": project_id,
                "memories": batch,
            }
            response = BulkStoreResponse(**(await self._request("POST", "/v1/memory/bulk-store", json_body=payload)))
            aggregate.stored += response.stored
            aggregate.failed += response.failed
            aggregate.memory_ids.extend(response.memory_ids)
        return aggregate

    async def query(
        self,
        query: str,
        agent_id: str,
        *,
        project_id: str | None = None,
        top_k: int = 10,
        summarize: bool = False,
    ) -> QueryResponse:
        payload: dict[str, Any] = {
            "query": query,
            "agent_id": agent_id,
            "top_k": top_k,
            "summarize": summarize,
        }
        if project_id:
            payload["project_id"] = project_id
        return QueryResponse(**(await self._request("POST", "/v1/memory/query", json_body=payload)))

    async def update(self, memory_id: str, *, importance: float | None = None, tags: list[str] | None = None, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if importance is not None:
            payload["importance"] = importance
        if tags is not None:
            payload["tags"] = tags
        if metadata is not None:
            payload["metadata"] = metadata
        return await self._request("PATCH", f"/v1/memory/{memory_id}", json_body=payload)

    async def delete(self, memory_id: str) -> dict[str, Any]:
        return await self._request("DELETE", f"/v1/memory/{memory_id}")

    async def summarize(self, memory_ids: list[str], agent_id: str, level: str = "standard", target_tokens: int | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "memory_ids": memory_ids,
            "agent_id": agent_id,
            "level": level,
        }
        if target_tokens is not None:
            payload["target_tokens"] = target_tokens
        return await self._request("POST", "/v1/summarize", json_body=payload)

    async def list_agents(self, *, limit: int = 50, cursor: str | None = None, project_id: str | None = None) -> PaginatedResponse:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if project_id:
            params["project_id"] = project_id
        return PaginatedResponse(**(await self._request("GET", "/v1/agents", params=params)))

    async def create_agent(self, name: str, project_id: str | None = None, framework: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name}
        if project_id:
            payload["project_id"] = project_id
        if framework:
            payload["framework"] = framework
        return await self._request("POST", "/v1/agents", json_body=payload)

    async def list_projects(self, *, limit: int = 50, cursor: str | None = None) -> PaginatedResponse:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        return PaginatedResponse(**(await self._request("GET", "/v1/projects", params=params)))

    async def create_project(self, name: str, domain: str | None = None, conflict_strategy: str = "LATEST_WINS") -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name, "conflict_strategy": conflict_strategy}
        if domain:
            payload["domain"] = domain
        return await self._request("POST", "/v1/projects", json_body=payload)

    async def graph_update(self, agent_id: str, project_id: str, entities: list[dict] | None = None, relations: list[dict] | None = None) -> dict[str, Any]:
        payload = {
            "agent_id": agent_id,
            "project_id": project_id,
            "entities": entities or [],
            "relations": relations or [],
        }
        return await self._request("POST", "/v1/graph/update", json_body=payload)

    async def graph_traverse(self, node_id: str, depth: int = 2, relation_types: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"node_id": node_id, "depth": depth}
        if relation_types:
            params["relation_types"] = relation_types
        return await self._request("GET", "/v1/graph/traverse", params=params)

    async def get_audit_log(self, *, cursor: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        return await self._request("GET", "/v1/audit-log", params=params)

    async def get_usage(
        self,
        *,
        start: str | None = None,
        end: str | None = None,
        event_type: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> PaginatedResponse:
        params: dict[str, Any] = {"limit": limit}
        if start:
            params["start"] = start
        if end:
            params["end"] = end
        if event_type:
            params["event_type"] = event_type
        if cursor:
            params["cursor"] = cursor
        return PaginatedResponse(**(await self._request("GET", "/v1/usage", params=params)))
