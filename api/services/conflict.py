"""
ConflictService: detect and resolve contradictions between memory chunks.

Detection pipeline (in order):
1. Query the vector store for the top-20 semantically similar memories
   (raw cosine similarity > 0.75).
2. For each candidate pair (new memory, candidate):
   a. If an LLM key is configured, ask the LLM whether the two texts
      contradict each other (returns confidence 0-1).
   b. Otherwise fall back to a lightweight heuristic that checks for
      negation of key phrases.
3. If confidence > CONFLICT_THRESHOLD (default 0.80):
   - Set conflict_flags on both Qdrant payloads.
   - Write a CONTRADICTS edge in Neo4j.
   - Apply the project's resolution strategy.

Resolution strategies:
  LATEST_WINS    -- set the existing memory's decay_score to 0.0 (demote).
  HIGHEST_SCORE  -- demote whichever memory has lower importance.
  KEEP_BOTH      -- flag both memories, no further action.
  MANUAL         -- flag both memories, leave resolution to a human.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from api.config import Settings

if TYPE_CHECKING:
    from api.services.graph_store import GraphStoreService
    from api.services.vector_store import VectorStoreService

# Negation words that often signal a contradiction.
_NEGATION_WORDS: frozenset[str] = frozenset(
    {
        "not",
        "no",
        "never",
        "neither",
        "nor",
        "cannot",
        "can't",
        "won't",
        "isn't",
        "aren't",
        "wasn't",
        "weren't",
        "doesn't",
        "don't",
        "didn't",
        "hasn't",
        "haven't",
        "hadn't",
        "shouldn't",
        "wouldn't",
        "couldn't",
        "mustn't",
        "without",
    }
)

# Minimum cosine similarity for a candidate to be considered a potential conflict.
_CANDIDATE_COSINE_THRESHOLD: float = 0.75

# Maximum candidates to compare per new memory.
_CANDIDATE_LIMIT: int = 20


def _tokenize(text: str) -> set[str]:
    """Return a set of lower-cased word tokens from *text*."""
    return set(re.findall(r"\b[a-z]+\b", text.lower()))


class ConflictService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._anthropic_client: Any = None
        self._openai_client: Any = None
        self._llm_available: bool = False

    # ------------------------------------------------------------------
    # Internal: LLM clients (lazy init)
    # ------------------------------------------------------------------

    async def _ensure_llm_client(self) -> None:
        """Initialise an LLM client if a key is configured and not yet loaded."""
        if self._llm_available:
            return

        if self._settings.resolved_anthropic_api_key:
            try:
                import anthropic

                self._anthropic_client = anthropic.AsyncAnthropic(
                    api_key=self._settings.resolved_anthropic_api_key
                )
                self._llm_available = True
                return
            except ImportError:
                pass  # anthropic not installed; fall through to OpenAI.

        if self._settings.resolved_openai_api_key:
            try:
                from openai import AsyncOpenAI

                self._openai_client = AsyncOpenAI(
                    api_key=self._settings.resolved_openai_api_key
                )
                self._llm_available = True
            except ImportError:
                pass  # openai not installed; LLM unavailable.

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def check_and_flag(
        self,
        namespace_id: str,
        memory_id: str,
        text: str,
        embedding: list[float],
        vector_store: "VectorStoreService",
        graph_store: "GraphStoreService",
        conflict_strategy: str = "LATEST_WINS",
    ) -> tuple[bool, list[str]]:
        """Detect conflicts for a newly stored memory and flag/resolve them.

        Args:
            namespace_id: Namespace in which the memory lives.
            memory_id: ID of the newly stored memory.
            text: Raw text of the newly stored memory.
            embedding: Pre-computed embedding vector for *text*.
            vector_store: Live VectorStoreService instance.
            graph_store: Live GraphStoreService instance.
            conflict_strategy: One of LATEST_WINS, HIGHEST_SCORE,
                KEEP_BOTH, MANUAL.

        Returns:
            (conflict_found, list_of_conflicting_memory_ids)
        """
        await self._ensure_llm_client()

        # Fetch candidates with raw cosine similarity > threshold.
        candidates = await vector_store.query(
            namespace_id=namespace_id,
            query_embedding=embedding,
            top_k=_CANDIDATE_LIMIT,
            min_score=None,  # We filter on cosine_sim below, not composite.
        )

        conflicting_ids: list[str] = []

        for candidate in candidates:
            cid = candidate.get("memory_id", "")
            if cid == memory_id:
                continue  # Skip self.

            cosine_sim = candidate.get("cosine_sim", 0.0)
            if cosine_sim < _CANDIDATE_COSINE_THRESHOLD:
                continue  # Not similar enough to be a candidate.

            candidate_text = candidate.get("text", "")
            if not candidate_text:
                continue

            # Determine contradiction confidence.
            if self._llm_available:
                confidence = await self._llm_contradiction_check(text, candidate_text)
            else:
                confidence = await self._heuristic_check(text, candidate_text)

            if confidence > self._settings.CONFLICT_THRESHOLD:
                conflicting_ids.append(cid)
                await self._flag_conflict(
                    namespace_id=namespace_id,
                    new_id=memory_id,
                    existing_id=cid,
                    confidence=confidence,
                    vector_store=vector_store,
                    graph_store=graph_store,
                )
                await self._resolve(
                    namespace_id=namespace_id,
                    new_id=memory_id,
                    existing_id=cid,
                    strategy=conflict_strategy,
                    candidate=candidate,
                    vector_store=vector_store,
                    graph_store=graph_store,
                )

        return bool(conflicting_ids), conflicting_ids

    # ------------------------------------------------------------------
    # Internal: detection
    # ------------------------------------------------------------------

    async def _llm_contradiction_check(
        self, text_a: str, text_b: str
    ) -> float:
        """Ask an LLM whether *text_a* and *text_b* are contradictory.

        Returns a confidence score in [0.0, 1.0].
        """
        system_prompt = (
            "You are a contradiction detector. "
            "Given two statements, reply with ONLY a JSON object of the form "
            '{"contradiction": true, "confidence": 0.95} '
            "where confidence is a float 0-1 indicating how sure you are that "
            "the statements contradict each other (1.0 = definitely contradictory, "
            "0.0 = definitely consistent)."
        )
        user_prompt = (
            f"Statement A: {text_a}\n\nStatement B: {text_b}\n\n"
            "Do these statements contradict each other?"
        )

        raw: str = ""
        try:
            if self._anthropic_client is not None:

                message = await self._anthropic_client.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=64,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_prompt}],
                )
                raw = message.content[0].text.strip()
            elif self._openai_client is not None:
                response = await self._openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    max_tokens=64,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                raw = response.choices[0].message.content.strip()
        except Exception:
            # Any LLM error falls back to the heuristic.
            return await self._heuristic_check(text_a, text_b)

        # Parse the JSON response.
        import json

        try:
            data = json.loads(raw)
            confidence = float(data.get("confidence", 0.0))
            if not data.get("contradiction", False):
                confidence = 0.0
            return max(0.0, min(1.0, confidence))
        except (json.JSONDecodeError, ValueError, TypeError):
            # If the LLM didn't return valid JSON, fall back to heuristic.
            return await self._heuristic_check(text_a, text_b)

    async def _heuristic_check(self, text_a: str, text_b: str) -> float:
        """Lightweight heuristic to estimate contradiction confidence.

        Strategy:
        1. Find content words shared between the two texts (topic overlap).
        2. Check whether one text contains negations that apply to shared terms.
        3. Score = overlap_ratio * negation_boost, clamped to [0.0, 1.0].

        This is intentionally conservative -- the LLM path is preferred.
        """
        tokens_a = _tokenize(text_a)
        tokens_b = _tokenize(text_b)

        # Exclude stopwords and negation words themselves from overlap.
        stopwords = frozenset(
            {
                "the",
                "a",
                "an",
                "is",
                "are",
                "was",
                "were",
                "be",
                "been",
                "being",
                "it",
                "its",
                "in",
                "on",
                "at",
                "to",
                "of",
                "and",
                "or",
                "that",
                "this",
                "with",
                "for",
                "as",
                "by",
                "from",
            }
        )
        content_a = tokens_a - stopwords - _NEGATION_WORDS
        content_b = tokens_b - stopwords - _NEGATION_WORDS

        if not content_a or not content_b:
            return 0.0

        shared = content_a & content_b
        if not shared:
            return 0.0

        overlap_ratio = len(shared) / min(len(content_a), len(content_b))

        # Check whether negation words appear near shared terms in either text.
        negations_in_a = bool(tokens_a & _NEGATION_WORDS)
        negations_in_b = bool(tokens_b & _NEGATION_WORDS)

        # A contradiction is likely if the overlap is high and exactly one
        # of the two texts contains negation.
        both_negate = negations_in_a and negations_in_b
        one_negates = negations_in_a ^ negations_in_b

        if one_negates:
            score = overlap_ratio * 0.80
        elif both_negate:
            # Both negate -- could be a double-negative, less likely a contradiction.
            score = overlap_ratio * 0.30
        else:
            # Neither negates -- almost certainly not a contradiction.
            score = overlap_ratio * 0.10

        return max(0.0, min(1.0, score))

    # ------------------------------------------------------------------
    # Internal: flagging and resolution
    # ------------------------------------------------------------------

    async def _flag_conflict(
        self,
        namespace_id: str,
        new_id: str,
        existing_id: str,
        confidence: float,
        vector_store: "VectorStoreService",
        graph_store: "GraphStoreService",
    ) -> None:
        """Add conflict_flags entries to both memories and write a CONTRADICTS edge."""
        await vector_store.flag_conflict(
            namespace_id,
            new_id,
            {"conflicting_id": existing_id, "confidence": confidence},
        )
        await vector_store.flag_conflict(
            namespace_id,
            existing_id,
            {"conflicting_id": new_id, "confidence": confidence},
        )

        # Write a CONTRADICTS edge in Neo4j.
        await graph_store.add_edge(
            namespace_id=namespace_id,
            from_id=new_id,
            to_id=existing_id,
            relation_type="CONTRADICTS",
            metadata={"confidence": confidence},
        )

    async def _resolve(
        self,
        namespace_id: str,
        new_id: str,
        existing_id: str,
        strategy: str,
        candidate: dict[str, Any],
        vector_store: "VectorStoreService",
        graph_store: "GraphStoreService",
    ) -> None:
        """Apply the conflict resolution strategy.

        Args:
            namespace_id: Namespace scope.
            new_id: ID of the newly stored (winning/newer) memory.
            existing_id: ID of the older conflicting memory.
            strategy: Resolution strategy name.
            candidate: The payload dict of the existing memory (from query).
            vector_store: Live VectorStoreService.
            graph_store: Live GraphStoreService.
        """
        strategy = strategy.upper()

        if strategy == "LATEST_WINS":
            # Demote the existing memory by zeroing its decay score.
            await vector_store.update_payload(
                namespace_id,
                existing_id,
                {"decay_score": 0.0},
            )
            # Record the supersession in Neo4j.
            await graph_store.add_edge(
                namespace_id=namespace_id,
                from_id=new_id,
                to_id=existing_id,
                relation_type="SUPERSEDES",
                metadata={"strategy": "LATEST_WINS"},
            )

        elif strategy == "HIGHEST_SCORE":
            # Fetch both memories' importance values and demote the weaker one.
            new_records = await vector_store.get_by_ids(namespace_id, [new_id])
            new_importance = (
                float(new_records[0].get("importance", 0.5)) if new_records else 0.5
            )
            existing_importance = float(candidate.get("importance", 0.5))

            if new_importance >= existing_importance:
                # New memory wins; demote existing.
                await vector_store.update_payload(
                    namespace_id,
                    existing_id,
                    {"decay_score": 0.0},
                )
                await graph_store.add_edge(
                    namespace_id=namespace_id,
                    from_id=new_id,
                    to_id=existing_id,
                    relation_type="SUPERSEDES",
                    metadata={"strategy": "HIGHEST_SCORE"},
                )
            else:
                # Existing memory wins; demote new.
                await vector_store.update_payload(
                    namespace_id,
                    new_id,
                    {"decay_score": 0.0},
                )
                await graph_store.add_edge(
                    namespace_id=namespace_id,
                    from_id=existing_id,
                    to_id=new_id,
                    relation_type="SUPERSEDES",
                    metadata={"strategy": "HIGHEST_SCORE"},
                )

        elif strategy == "KEEP_BOTH":
            # Both memories remain; conflict_flags are already set.
            pass

        elif strategy == "MANUAL":
            # Flag only; no automated resolution.
            pass

        else:
            # Unknown strategy -- default to KEEP_BOTH (safest).
            pass
