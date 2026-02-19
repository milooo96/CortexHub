from fastapi import Request
from redis.asyncio import Redis

from api.config import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_embedding_service(request: Request):
    return request.app.state.embedding_service


def get_vector_store(request: Request):
    return request.app.state.vector_store


def get_graph_store(request: Request):
    return request.app.state.graph_store


def get_conflict_service(request: Request):
    return request.app.state.conflict_service


def get_summarizer(request: Request):
    return request.app.state.summarizer


async def get_namespace_id(request: Request) -> str:
    """Return namespace_id set by auth middleware."""
    return request.state.namespace_id


def get_redis(request: Request) -> Redis | None:
    return getattr(request.app.state, "redis", None)
