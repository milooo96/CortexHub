import pytest

from api.config import settings
from api.services.summarizer import SummarizerService


@pytest.mark.asyncio
async def test_extractive_summary_returns_first_sentences():
    service = SummarizerService(settings)
    summary = await service.summarize(
        texts=["First sentence. Second sentence. Third sentence."],
        level="brief",
        target_tokens=100,
    )
    assert "First sentence." in summary
