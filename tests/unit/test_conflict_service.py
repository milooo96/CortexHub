import pytest

from api.config import settings
from api.services.conflict import ConflictService


@pytest.mark.asyncio
async def test_heuristic_flags_negation():
    service = ConflictService(settings)
    score = await service._heuristic_check("The sky is blue", "The sky is not blue")
    assert score > 0.5


@pytest.mark.asyncio
async def test_heuristic_agreement_returns_low_score():
    service = ConflictService(settings)
    score = await service._heuristic_check("The sky is blue", "The sky is blue")
    assert score < 0.2
