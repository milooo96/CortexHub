"""
Audit log retrieval.

Endpoints:
- GET /v1/audit-log → list of audit events (paginated)
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from api.db.postgres import AuditLog, get_db
from api.dependencies import get_namespace_id
from api.models import AuditEvent

router = APIRouter(tags=["audit"])


def _parse_cursor(cursor: str) -> datetime:
    try:
        return datetime.fromisoformat(cursor)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid cursor value: {cursor}",
        ) from exc


@router.get("/audit-log", response_model=list[AuditEvent])
async def get_audit_log(
    namespace_id: str = Depends(get_namespace_id),
    cursor: str | None = Query(None, description="ISO timestamp to page from"),
    limit: int = Query(50, ge=1, le=200),
    db=Depends(get_db),
) -> list[AuditEvent]:
    stmt = select(AuditLog).where(AuditLog.namespace_id == namespace_id)
    if cursor:
        cutoff = _parse_cursor(cursor)
        stmt = stmt.where(AuditLog.ts < cutoff)

    stmt = stmt.order_by(AuditLog.ts.desc()).limit(limit)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    return [
        AuditEvent(
            id=row.id,
            namespace_id=row.namespace_id,
            agent_id=row.agent_id,
            action=row.action,
            resource_id=row.resource_id,
            metadata=row.metadata_json,
            ts=row.ts.isoformat(),
        )
        for row in rows
    ]
