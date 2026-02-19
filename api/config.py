from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "CortexHub"
    APP_VERSION: str = "0.1.2"
    DEBUG: bool = False

    DEV_MODE: bool = True
    AUTO_CREATE_SCHEMA: bool = False
    LEGACY_AUTH_ENABLED: bool = False

    POSTGRES_URL: str = "postgresql+asyncpg://cortex:cortex@postgres:5432/cortexhub"

    QDRANT_HOST: str = "qdrant"
    QDRANT_PORT: int = 6333
    VECTOR_SIZE: int = 384

    NEO4J_URI: str = "bolt://neo4j:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "cortexhub"

    REDIS_URL: str = "redis://redis:6379/0"
    CELERY_BROKER_URL: str = "redis://redis:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/2"

    EMBEDDING_PROVIDER: str = "fastembed"
    FASTEMBED_MODEL: str = "BAAI/bge-small-en-v1.5"
    FASTEMBED_CACHE_DIR: str = ".fastembed_cache"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"

    ANTHROPIC_API_KEY: Optional[str] = None
    LLM_PROVIDER: str = "anthropic"

    RATE_LIMIT_RPS: int = 100
    RATE_LIMIT_BURST: int = 200

    S3_ENDPOINT: Optional[str] = None
    S3_BUCKET: str = "cortexhub-archive"
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None

    CONFLICT_THRESHOLD: float = 0.80
    SUMMARIZE_TRIGGER_COUNT: int = 50

    OTEL_ENABLED: bool = False
    OTEL_EXPORTER_ENDPOINT: Optional[str] = None
    OTEL_SERVICE_NAME: str = "cortexhub-api"

    METRICS_REQUIRE_AUTH: bool = False
    METRICS_ALLOW_CIDRS: str = "127.0.0.1/32,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"

    SECRETS_BACKEND: str = "env"  # env | aws_ssm | vault

    # Brain / Ingestion pipeline
    TOKENIZER_ENCODING: str = "o200k_base"
    TOKENIZER_MODEL_OVERRIDE: Optional[str] = None
    UPLOAD_MAX_MB: int = 200
    UPLOAD_STAGING_DIR: str = "/app/data/uploads"
    OCR_ENABLED: bool = True
    OCR_LANGUAGES: str = "eng+deu+fra+spa+ita+por+nld+pol+tur+rus+ukr+ara+jpn+kor+chi_sim+chi_tra"
    OCR_DPI: int = 300
    OCR_TEXT_DENSITY_THRESHOLD: float = 0.1
    INGESTION_CONCURRENCY: int = 1
    INGESTION_RETRY_LIMIT: int = 3

    def resolved(self, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if value.startswith("secret://"):
            return resolve_secret(value.removeprefix("secret://"), self)
        return value

    def sync_postgres_url(self) -> str:
        url = self.resolved(self.POSTGRES_URL) or self.POSTGRES_URL
        if "+asyncpg" in url:
            return url.replace("+asyncpg", "+psycopg")
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @property
    def resolved_postgres_url(self) -> str:
        return self.resolved(self.POSTGRES_URL) or self.POSTGRES_URL

    @property
    def resolved_neo4j_password(self) -> str:
        return self.resolved(self.NEO4J_PASSWORD) or self.NEO4J_PASSWORD

    @property
    def resolved_openai_api_key(self) -> Optional[str]:
        return self.resolved(self.OPENAI_API_KEY)

    @property
    def resolved_anthropic_api_key(self) -> Optional[str]:
        return self.resolved(self.ANTHROPIC_API_KEY)


@lru_cache(maxsize=256)
def _read_secret(secret_key: str, backend: str) -> str:
    if backend == "env":
        value = os.getenv(secret_key)
        if value is None:
            raise RuntimeError(f"Missing secret '{secret_key}' in environment.")
        return value

    if backend == "aws_ssm":
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("boto3 is required for aws_ssm secrets backend.") from exc

        client = boto3.client("ssm")
        response = client.get_parameter(Name=secret_key, WithDecryption=True)
        return response["Parameter"]["Value"]

    if backend == "vault":
        vault_addr = os.getenv("VAULT_ADDR")
        vault_token = os.getenv("VAULT_TOKEN")
        if not vault_addr or not vault_token:
            raise RuntimeError("VAULT_ADDR and VAULT_TOKEN are required for vault backend.")

        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError("httpx is required for vault secrets backend.") from exc

        url = f"{vault_addr.rstrip('/')}/v1/{secret_key.lstrip('/')}"
        with httpx.Client(timeout=10) as client:
            response = client.get(url, headers={"X-Vault-Token": vault_token})
        response.raise_for_status()
        payload = response.json().get("data", {})
        if "data" in payload and isinstance(payload["data"], dict):
            payload = payload["data"]
        if not payload:
            raise RuntimeError(f"Vault secret '{secret_key}' returned empty data.")
        if isinstance(payload, dict):
            if "value" in payload:
                return str(payload["value"])
            first_key = next(iter(payload))
            return str(payload[first_key])
        return str(payload)

    raise RuntimeError(f"Unsupported SECRETS_BACKEND '{backend}'.")


def resolve_secret(secret_key: str, settings_obj: Settings | None = None) -> str:
    cfg = settings_obj or settings
    return _read_secret(secret_key, cfg.SECRETS_BACKEND)


settings = Settings()


def get_settings() -> Settings:
    return settings
