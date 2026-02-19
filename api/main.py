"""Application entry point for CortexHub FastAPI."""

from __future__ import annotations

import ipaddress
import logging
import time
from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import select
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.config import settings
from api.db.postgres import AsyncSessionLocal, Namespace, init_db
from api.middleware.auth import AuthMiddleware
from api.middleware.idempotency import IdempotencyMiddleware
from api.middleware.rate_limit import RateLimitMiddleware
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
    health as health_router,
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
from api.routers import (
    brain as brain_router,
)
from api.services.conflict import ConflictService
from api.services.embedding import EmbeddingService
from api.services.graph_store import GraphStoreService
from api.services.summarizer import SummarizerService
from api.services.vector_store import VectorStoreService


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.add_log_level,
            structlog.processors.dict_tracebacks,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(level=logging.INFO)


configure_logging()
logger = structlog.get_logger("cortexhub")


def configure_metrics(app: FastAPI) -> None:
    try:
        from prometheus_fastapi_instrumentator import Instrumentator

        Instrumentator().instrument(app).expose(app, include_in_schema=False)
    except ImportError:
        logger.warning("metrics.disabled", reason="prometheus-fastapi-instrumentator not installed")


def configure_otel(app: FastAPI) -> None:
    if not settings.OTEL_ENABLED:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning("otel.disabled", reason="opentelemetry packages not installed")
        return

    if not settings.OTEL_EXPORTER_ENDPOINT:
        logger.warning("otel.disabled", reason="OTEL_EXPORTER_ENDPOINT missing")
        return

    resource = Resource.create({"service.name": settings.OTEL_SERVICE_NAME})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=settings.OTEL_EXPORTER_ENDPOINT)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)


def _is_metrics_allowed(request: Request) -> bool:
    if settings.METRICS_REQUIRE_AUTH:
        namespace_id = getattr(request.state, "namespace_id", "anonymous")
        return namespace_id not in {"anonymous", ""}

    client_host = request.client.host if request.client else ""
    if not client_host:
        return False

    try:
        client_ip = ipaddress.ip_address(client_host)
    except ValueError:
        return False

    cidrs = [chunk.strip() for chunk in settings.METRICS_ALLOW_CIDRS.split(",") if chunk.strip()]
    for cidr in cidrs:
        try:
            if client_ip in ipaddress.ip_network(cidr, strict=False):
                return True
        except ValueError:
            continue
    return False


def create_app() -> FastAPI:
    app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(RateLimitMiddleware)
    configure_metrics(app)
    configure_otel(app)

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        details: dict[str, Any] = exc.detail if isinstance(exc.detail, dict) else {}
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"HTTP_{exc.status_code}",
                    "message": message,
                    "details": details,
                    "request_id": request_id,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def starlette_http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        details: dict[str, Any] = exc.detail if isinstance(exc.detail, dict) else {}
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"HTTP_{exc.status_code}",
                    "message": message,
                    "details": details,
                    "request_id": request_id,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": {"errors": exc.errors()},
                    "request_id": request_id,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("request.unhandled_exception", error=str(exc))
        request_id = getattr(request.state, "request_id", "")
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected error occurred.",
                    "details": {},
                    "request_id": request_id,
                }
            },
        )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()

        if request.url.path == "/metrics" and not _is_metrics_allowed(request):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Metrics endpoint is restricted.",
                        "details": {},
                        "request_id": getattr(request.state, "request_id", ""),
                    }
                },
            )

        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.exception(
                "request.error",
                method=request.method,
                path=request.url.path,
                latency_ms=elapsed_ms,
                namespace=getattr(request.state, "namespace_id", "anonymous"),
                request_id=getattr(request.state, "request_id", ""),
            )
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "An unexpected error occurred.",
                        "details": {},
                        "request_id": getattr(request.state, "request_id", ""),
                    }
                },
            )

        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            "request.complete",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            latency_ms=elapsed_ms,
            namespace=getattr(request.state, "namespace_id", "anonymous"),
            request_id=getattr(request.state, "request_id", ""),
        )
        return response

    @app.on_event("startup")
    async def startup_event() -> None:
        app.state.settings = settings
        await init_db()

        # DEV_MODE uses a fixed namespace; ensure the FK target exists.
        if settings.DEV_MODE:
            async with AsyncSessionLocal() as session:
                existing = await session.execute(
                    select(Namespace).where(Namespace.id == "dev-namespace")
                )
                if existing.scalar_one_or_none() is None:
                    session.add(
                        Namespace(
                            id="dev-namespace",
                            name="Development Namespace",
                            settings_json={},
                        )
                    )
                    await session.commit()

        redis_client = Redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        app.state.redis = redis_client

        embedding_service = EmbeddingService(settings)
        await embedding_service.initialize()
        app.state.embedding_service = embedding_service

        vector_store = VectorStoreService(settings, embedding_service, redis_client)
        await vector_store.initialize()
        app.state.vector_store = vector_store

        graph_store = GraphStoreService(settings)
        await graph_store.initialize()
        app.state.graph_store = graph_store

        app.state.conflict_service = ConflictService(settings)
        app.state.summarizer = SummarizerService(settings)

        logger.info("startup.complete", version=settings.APP_VERSION)

    @app.on_event("shutdown")
    async def shutdown_event() -> None:
        redis_client = getattr(app.state, "redis", None)
        if isinstance(redis_client, Redis):
            await redis_client.close()

        vector_store = getattr(app.state, "vector_store", None)
        if vector_store is not None:
            await vector_store.close()

        graph_store = getattr(app.state, "graph_store", None)
        if graph_store is not None:
            await graph_store.close()

        logger.info("shutdown.complete")

    app.include_router(health_router.router, prefix="/v1")
    app.include_router(memory_router.router, prefix="/v1")
    app.include_router(graph_router.router, prefix="/v1")
    app.include_router(auth_router.router, prefix="/v1")
    app.include_router(agents_router.router, prefix="/v1")
    app.include_router(projects_router.router, prefix="/v1")
    app.include_router(audit_router.router, prefix="/v1")
    app.include_router(summarize_router.router, prefix="/v1")
    app.include_router(usage_router.router, prefix="/v1")
    app.include_router(brain_router.router, prefix="/v1")
    return app


app = create_app()
