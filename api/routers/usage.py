"""Usage reporting endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, select

from api.db.postgres import UsageEvent, get_db
from api.dependencies import get_namespace_id
from api.models import PaginatedResponse, UsageEventResponse

router = APIRouter(tags=["usage"])


def _parse_ts(value: str | None, field_name: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid {field_name} timestamp.") from exc


@router.get("/usage", response_model=PaginatedResponse[UsageEventResponse])
async def get_usage(
    namespace_id: str = Depends(get_namespace_id),
    start: str | None = Query(None, description="ISO timestamp start inclusive"),
    end: str | None = Query(None, description="ISO timestamp end exclusive"),
    event_type: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, description="ISO timestamp cursor"),
    db=Depends(get_db),
) -> PaginatedResponse[UsageEventResponse]:
    start_ts = _parse_ts(start, "start")
    end_ts = _parse_ts(end, "end")
    cursor_ts = _parse_ts(cursor, "cursor")

    base_conditions = [UsageEvent.namespace_id == namespace_id]
    if start_ts is not None:
        base_conditions.append(UsageEvent.ts >= start_ts)
    if end_ts is not None:
        base_conditions.append(UsageEvent.ts < end_ts)
    if event_type:
        base_conditions.append(UsageEvent.event_type == event_type)

    conditions = list(base_conditions)
    if cursor_ts is not None:
        conditions.append(UsageEvent.ts < cursor_ts)

    stmt = (
        select(UsageEvent)
        .where(and_(*conditions))
        .order_by(UsageEvent.ts.desc())
        .limit(limit + 1)
    )
    rows = (await db.execute(stmt)).scalars().all()

    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = rows[-1].ts.isoformat() if has_more and rows else None

    total_stmt = select(func.count()).select_from(UsageEvent).where(and_(*base_conditions))
    total = int((await db.execute(total_stmt)).scalar_one())

    items = [
        UsageEventResponse(
            id=row.id,
            namespace_id=row.namespace_id,
            agent_id=row.agent_id,
            project_id=row.project_id,
            event_type=row.event_type,
            units=row.units,
            metadata=row.metadata_json,
            ts=row.ts.isoformat(),
        )
        for row in rows
    ]

    return PaginatedResponse(items=items, total=total, cursor=next_cursor)
