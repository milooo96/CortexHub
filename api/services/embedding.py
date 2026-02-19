"""
EmbeddingService: wraps fastembed (default, local ONNX) and OpenAI.
Uses fastembed if EMBEDDING_PROVIDER="fastembed" or no OPENAI_API_KEY.
Uses OpenAI if EMBEDDING_PROVIDER="openai" and OPENAI_API_KEY is set.
fastembed model: BAAI/bge-small-en-v1.5 -> 384-dim vectors.
OpenAI model: text-embedding-3-small -> 1536-dim vectors.
"""

import asyncio
import logging
from pathlib import Path
from typing import Any

from api.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._fastembed_model: Any = None
        self._openai_client: Any = None
        self._provider: str = settings.EMBEDDING_PROVIDER

    async def initialize(self) -> None:
        """Load embedding model on startup."""
        if self._provider == "openai" and self._settings.resolved_openai_api_key:
            from openai import AsyncOpenAI

            self._openai_client = AsyncOpenAI(api_key=self._settings.resolved_openai_api_key)
        else:
            # fastembed: runs in a thread pool (CPU-bound ONNX inference)
            from fastembed import TextEmbedding

            loop = asyncio.get_event_loop()

            def _load_model() -> "TextEmbedding":
                cache_dir = Path(self._settings.FASTEMBED_CACHE_DIR)
                try:
                    cache_dir.mkdir(parents=True, exist_ok=True)
                except PermissionError:
                    fallback = Path("/tmp/.fastembed_cache")
                    fallback.mkdir(parents=True, exist_ok=True)
                    logger.warning(
                        "fastembed.cache_dir_unwritable requested=%s fallback=%s",
                        cache_dir,
                        fallback,
                    )
                    cache_dir = fallback

                return TextEmbedding(
                    model_name=self._settings.FASTEMBED_MODEL,
                    cache_dir=str(cache_dir),
                )

            self._fastembed_model = await loop.run_in_executor(None, _load_model)
            self._provider = "fastembed"

    async def embed(self, text: str) -> list[float]:
        """Embed a single text string and return a vector."""
        results = await self.embed_batch([text])
        return results[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of texts and return a list of vectors."""
        if self._provider == "openai" and self._openai_client is not None:
            response = await self._openai_client.embeddings.create(
                model=self._settings.OPENAI_EMBEDDING_MODEL,
                input=texts,
            )
            return [item.embedding for item in response.data]
        else:
            if self._fastembed_model is None:
                raise RuntimeError(
                    "EmbeddingService has not been initialized. Call initialize() first."
                )
            # fastembed is synchronous — run in executor to avoid blocking the event loop
            loop = asyncio.get_event_loop()

            def _embed() -> list[list[float]]:
                return [emb.tolist() for emb in self._fastembed_model.embed(texts)]

            return await loop.run_in_executor(None, _embed)
