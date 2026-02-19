"""
Memory decay scoring.

decay_score = e^(-lambda * days_since_last_access)

Lambda (lambda) by memory type:
  short_term: 0.693  (half-life = 1 day)
  mid_term:   0.099  (half-life = 7 days)
  long_term:  0.010  (half-life = 70 days)
  episodic:   0.050  (half-life ~= 14 days)
  semantic:   0.001  (half-life ~= 693 days -- nearly permanent)

Composite relevance score:
  final = cosine_sim*0.60 + importance*0.25 + decay_score*0.15
"""

import math

LAMBDA: dict[str, float] = {
    "short_term": 0.693,
    "mid_term":   0.099,
    "long_term":  0.010,
    "episodic":   0.050,
    "semantic":   0.001,
}


def get_lambda(memory_type: str) -> float:
    """Return the decay constant (lambda) for the given memory type.

    Falls back to mid_term (0.099) for unknown types.
    """
    return LAMBDA.get(memory_type, 0.099)


def compute_decay(memory_type: str, days_since_access: float) -> float:
    """Compute the exponential decay score for a memory.

    Args:
        memory_type: One of the recognised memory type strings.
        days_since_access: Number of days elapsed since the memory was last
            accessed. Negative values are clamped to 0.

    Returns:
        A float in [0.0, 1.0] representing how much of the memory's
        relevance has been retained.
    """
    lam = get_lambda(memory_type)
    score = math.exp(-lam * max(0.0, days_since_access))
    return max(0.0, min(1.0, score))


def compute_score(
    cosine_sim: float,
    importance: float,
    decay_score: float,
) -> float:
    """Compute the composite relevance score for a retrieved memory chunk.

    Args:
        cosine_sim: Cosine similarity between the query vector and the memory
            vector. Expected range [0.0, 1.0].
        importance: User/system-assigned importance value. Expected range
            [0.0, 1.0].
        decay_score: Pre-computed decay score from :func:`compute_decay`.
            Expected range [0.0, 1.0].

    Returns:
        Weighted composite score in [0.0, 1.0] (assuming all inputs are in
        their expected ranges).
    """
    return (cosine_sim * 0.60) + (importance * 0.25) + (decay_score * 0.15)
