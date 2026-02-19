"""Agents CRUD endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from api.db.postgres import Agent, get_db
from api.dependencies import get_namespace_id
from api.models import AgentResponse, CreateAgentRequest, PaginatedResponse, UpdateAgentRequest

router = APIRouter(tags=["agents"])


def _format_agent(agent: Agent) -> AgentResponse:
    return AgentResponse(
        id=agent.id,
        namespace_id=agent.namespace_id,
        project_id=agent.project_id,
        name=agent.name,
        framework=agent.framework,
        created_at=agent.created_at.isoformat()
        if isinstance(agent.created_at, datetime)
        else agent.created_at,
    )


def _parse_cursor(cursor: str | None) -> datetime | None:
    if not cursor:
        return None
    try:
        parsed = datetime.fromisoformat(cursor)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid cursor format.") from exc


@router.post("/agents", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    body: CreateAgentRequest,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> AgentResponse:
    agent = Agent(
        namespace_id=namespace_id,
        project_id=body.project_id,
        name=body.name,
        framework=body.framework,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return _format_agent(agent)


@router.get("/agents", response_model=PaginatedResponse[AgentResponse])
async def list_agents(
    namespace_id: str = Depends(get_namespace_id),
    project_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, description="ISO timestamp cursor"),
    db=Depends(get_db),
) -> PaginatedResponse[AgentResponse]:
    created_before = _parse_cursor(cursor)

    stmt = select(Agent).where(Agent.namespace_id == namespace_id)
    total_stmt = select(func.count()).select_from(Agent).where(Agent.namespace_id == namespace_id)
    if project_id:
        stmt = stmt.where(Agent.project_id == project_id)
        total_stmt = total_stmt.where(Agent.project_id == project_id)
    if created_before is not None:
        stmt = stmt.where(Agent.created_at < created_before)

    stmt = stmt.order_by(Agent.created_at.desc()).limit(limit + 1)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = rows[-1].created_at.isoformat() if has_more and rows else None
    total = int((await db.execute(total_stmt)).scalar_one())

    return PaginatedResponse(
        items=[_format_agent(agent) for agent in rows],
        total=total,
        cursor=next_cursor,
    )


@router.patch("/agents/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: str,
    body: UpdateAgentRequest,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> AgentResponse:
    stmt = select(Agent).where(
        Agent.id == agent_id,
        Agent.namespace_id == namespace_id,
    )
    result = await db.execute(stmt)
    agent = result.scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")

    if body.name is not None:
        agent.name = body.name
    if body.project_id is not None:
        agent.project_id = body.project_id
    if body.framework is not None:
        agent.framework = body.framework

    await db.commit()
    await db.refresh(agent)
    return _format_agent(agent)


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    agent_id: str,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> None:
    stmt = select(Agent).where(
        Agent.id == agent_id,
        Agent.namespace_id == namespace_id,
    )
    result = await db.execute(stmt)
    agent = result.scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")

    await db.delete(agent)
    await db.commit()
