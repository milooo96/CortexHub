"""
SummarizerService: LLM-backed (or extractive fallback) text summarization.

Summarization levels:
  brief    -- 2-3 sentences, ~100 tokens
  standard -- structured key-point list, ~300 tokens
  detailed -- full synthesis with conflict highlights, ~600 tokens

LLM priority:
  1. Anthropic (claude-haiku-4-5-20251001) if ANTHROPIC_API_KEY is set.
  2. OpenAI (gpt-4o-mini) if OPENAI_API_KEY is set.
  3. Extractive fallback: returns the first N sentences from the input texts.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from api.config import Settings

# Token-to-word ratio approximation for the extractive fallback.
_WORDS_PER_TOKEN: float = 0.75

# Summarization level definitions.
_LEVELS: dict[str, dict[str, Any]] = {
    "brief": {
        "max_tokens": 100,
        "max_sentences": 3,
        "instruction": (
            "Write a concise 2-3 sentence summary of the following content. "
            "Focus only on the most important information."
        ),
    },
    "standard": {
        "max_tokens": 300,
        "max_sentences": 8,
        "instruction": (
            "Summarize the following content in a structured format. "
            "Use 3-5 bullet points to highlight the key ideas, facts, and conclusions. "
            "Be clear and informative."
        ),
    },
    "detailed": {
        "max_tokens": 600,
        "max_sentences": 20,
        "instruction": (
            "Provide a detailed synthesis of the following content. "
            "Cover all major points, highlight any conflicting information, "
            "and draw connections between related ideas. "
            "Organize your response with a brief introductory sentence, "
            "a numbered list of key points, and a short concluding sentence."
        ),
    },
}


def _split_sentences(text: str) -> list[str]:
    """Split *text* into individual sentences using a simple regex heuristic."""
    # Split on sentence-ending punctuation followed by whitespace or end-of-string.
    raw = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in raw if s.strip()]


class SummarizerService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._anthropic_client: Any = None
        self._openai_client: Any = None
        self._llm_provider: Optional[str] = None

    # ------------------------------------------------------------------
    # Lifecycle / lazy init
    # ------------------------------------------------------------------

    async def _ensure_llm_client(self) -> None:
        """Initialise an LLM client on first use if a key is available."""
        if self._llm_provider is not None:
            return  # Already initialised (or explicitly set to "none").

        if self._settings.resolved_anthropic_api_key:
            try:
                import anthropic

                self._anthropic_client = anthropic.AsyncAnthropic(
                    api_key=self._settings.resolved_anthropic_api_key
                )
                self._llm_provider = "anthropic"
                return
            except ImportError:
                pass  # Library not installed; try OpenAI.

        if self._settings.resolved_openai_api_key:
            try:
                from openai import AsyncOpenAI

                self._openai_client = AsyncOpenAI(
                    api_key=self._settings.resolved_openai_api_key
                )
                self._llm_provider = "openai"
                return
            except ImportError:
                pass

        # No LLM available.
        self._llm_provider = "none"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def summarize(
        self,
        texts: list[str],
        level: str = "standard",
        target_tokens: Optional[int] = None,
    ) -> str:
        """Summarize *texts* at the requested *level*.

        Args:
            texts: One or more text chunks to summarize together.
            level: "brief", "standard", or "detailed". Unknown levels
                fall back to "standard".
            target_tokens: Override the default max_tokens for this call.
                When None the level's default is used.

        Returns:
            A single summary string.
        """
        await self._ensure_llm_client()

        if not texts:
            return ""

        level_cfg = _LEVELS.get(level, _LEVELS["standard"])
        max_tokens: int = target_tokens if target_tokens is not None else level_cfg["max_tokens"]
        instruction: str = level_cfg["instruction"]
        max_sentences: int = level_cfg["max_sentences"]

        combined_text = "\n\n".join(t.strip() for t in texts if t.strip())
        if not combined_text:
            return ""

        if self._llm_provider in ("anthropic", "openai"):
            prompt = (
                f"{instruction}\n\n"
                "---\n"
                f"{combined_text}\n"
                "---\n\n"
                "Summary:"
            )
            try:
                return await self._llm_summarize(combined_text, prompt, max_tokens)
            except Exception:
                # Any LLM failure falls through to the extractive fallback.
                pass

        return self._extractive_summarize(texts, max_sentences)

    # ------------------------------------------------------------------
    # Internal: LLM path
    # ------------------------------------------------------------------

    async def _llm_summarize(
        self, combined_text: str, prompt: str, max_tokens: int
    ) -> str:
        """Call the configured LLM and return its completion.

        Args:
            combined_text: The raw text being summarized (unused directly --
                prompt already contains it, but kept for potential future use
                such as chunking or truncation).
            prompt: The full prompt to send to the LLM.
            max_tokens: Maximum number of tokens in the LLM response.

        Returns:
            The LLM's response text, stripped of leading/trailing whitespace.
        """
        if self._llm_provider == "anthropic" and self._anthropic_client is not None:
            message = await self._anthropic_client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            return message.content[0].text.strip()

        if self._llm_provider == "openai" and self._openai_client is not None:
            response = await self._openai_client.chat.completions.create(
                model="gpt-4o-mini",
                max_tokens=max_tokens,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an expert summarizer. "
                            "Respond with only the summary text."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            )
            return response.choices[0].message.content.strip()

        raise RuntimeError("No LLM client available for summarization.")

    # ------------------------------------------------------------------
    # Internal: extractive fallback
    # ------------------------------------------------------------------

    def _extractive_summarize(
        self, texts: list[str], max_sentences: int
    ) -> str:
        """Return the first *max_sentences* sentences from *texts*.

        Sentences are drawn in order from each text chunk until the limit
        is reached.  This ensures the summary always starts with the most
        important information (assumes texts are ordered by relevance).

        Args:
            texts: Input text chunks.
            max_sentences: Maximum number of sentences to include.

        Returns:
            A single string containing the selected sentences.
        """
        collected: list[str] = []
        for text in texts:
            if len(collected) >= max_sentences:
                break
            sentences = _split_sentences(text)
            for sentence in sentences:
                if len(collected) >= max_sentences:
                    break
                if sentence:
                    collected.append(sentence)

        return " ".join(collected)
