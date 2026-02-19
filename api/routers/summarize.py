"""
Summarization endpoints.

Endpoints:
- POST /v1/summarize → SummarizeResponse
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    get_namespace_id,
    get_summarizer,
    get_vector_store,
)
from api.models import SummarizeRequest, SummarizeResponse

router = APIRouter(tags=["summarize"])


@router.post("/summarize", response_model=SummarizeResponse)
async def summarize_payload(
    body: SummarizeRequest,
    namespace_id: str = Depends(get_namespace_id),
    vector_store=Depends(get_vector_store),
    summarizer=Depends(get_summarizer),
) -> SummarizeResponse:
    records = await vector_store.get_by_ids(namespace_id, body.memory_ids)
    if not records:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No memories found for the provided IDs.",
        )
    texts = [
        record.get("text", "")
        for record in records
        if not record.get("archived", False) and record.get("text")
    ]
    if not texts:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No active text chunks available to summarize.",
        )

    summary_text = await summarizer.summarize(
        texts=texts,
        level=body.level,
        target_tokens=body.target_tokens,
    )

    return SummarizeResponse(summary=summary_text, source_count=len(records))
