"""
TokenizerService: Exact token counting using tiktoken.

Uses o200k_base encoding by default (matches GPT-4o / Claude tokenization
approximation). Configurable via TOKENIZER_ENCODING and
TOKENIZER_MODEL_OVERRIDE settings.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Optional

logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _get_encoding(encoding_name: str):
    try:
        import tiktoken

        return tiktoken.get_encoding(encoding_name)
    except Exception as exc:
        logger.warning("tokenizer.fallback reason=%s", exc)
        return None


class TokenizerService:
    """Thin wrapper around tiktoken for exact token counting."""

    def __init__(
        self,
        encoding: str = "o200k_base",
        model_override: Optional[str] = None,
    ) -> None:
        self._encoding_name = encoding
        self._model_override = model_override
        self._enc = None

    def _get_enc(self):
        if self._enc is not None:
            return self._enc

        try:
            import tiktoken

            if self._model_override:
                try:
                    self._enc = tiktoken.encoding_for_model(self._model_override)
                    return self._enc
                except Exception:
                    pass

            self._enc = tiktoken.get_encoding(self._encoding_name)
        except Exception as exc:
            logger.warning("tokenizer.init_failed reason=%s – using char/4 fallback", exc)
            self._enc = None

        return self._enc

    def count(self, text: str) -> int:
        """Return the exact token count for *text*.

        Falls back to len(text) // 4 if tiktoken is unavailable.
        """
        if not text:
            return 0
        enc = self._get_enc()
        if enc is None:
            return max(1, len(text) // 4)
        try:
            return len(enc.encode(text, disallowed_special=()))
        except Exception:
            return max(1, len(text) // 4)

    def chunk_text(
        self,
        text: str,
        chunk_tokens: int = 800,
        overlap_tokens: int = 120,
    ) -> list[str]:
        """Split *text* into overlapping token-bounded chunks.

        Returns a list of text strings. Each chunk is at most *chunk_tokens*
        tokens long, with *overlap_tokens* tokens of context from the previous
        chunk.
        """
        if not text.strip():
            return []

        enc = self._get_enc()
        if enc is None:
            # Fallback: character-based splitting (1 token ≈ 4 chars)
            char_size = chunk_tokens * 4
            char_overlap = overlap_tokens * 4
            char_chunks: list[str] = []
            start = 0
            while start < len(text):
                end = start + char_size
                char_chunks.append(text[start:end])
                start += char_size - char_overlap
            return char_chunks

        try:
            tokens = enc.encode(text, disallowed_special=())
        except Exception:
            return [text]

        chunks: list[str] = []
        start = 0
        total = len(tokens)

        while start < total:
            end = min(start + chunk_tokens, total)
            chunk_tokens_slice = tokens[start:end]
            try:
                chunk_text = enc.decode(chunk_tokens_slice)
            except Exception:
                chunk_text = text[start * 4 : end * 4]
            chunks.append(chunk_text)
            if end >= total:
                break
            start = end - overlap_tokens

        return chunks
