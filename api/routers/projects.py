"""Projects CRUD endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from api.db.postgres import Project, get_db
from api.dependencies import get_namespace_id
from api.models import (
    CreateProjectRequest,
    PaginatedResponse,
    ProjectResponse,
    UpdateProjectRequest,
)

router = APIRouter(tags=["projects"])


def _format_project(project: Project) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        namespace_id=project.namespace_id,
        name=project.name,
        domain=project.domain,
        conflict_strategy=project.conflict_strategy,
        created_at=project.created_at.isoformat()
        if isinstance(project.created_at, datetime)
        else project.created_at,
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


@router.post("/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: CreateProjectRequest,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> ProjectResponse:
    project = Project(
        namespace_id=namespace_id,
        name=body.name,
        domain=body.domain,
        conflict_strategy=body.conflict_strategy,
    )
    db.add(project)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        error_text = str(exc.orig)
        if "uq_projects_namespace_name" in error_text or "duplicate key value" in error_text:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Project with this name already exists in this namespace.",
            ) from exc
        raise
    await db.refresh(project)
    return _format_project(project)


@router.get("/projects", response_model=PaginatedResponse[ProjectResponse])
async def list_projects(
    namespace_id: str = Depends(get_namespace_id),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, description="ISO timestamp cursor"),
    db=Depends(get_db),
) -> PaginatedResponse[ProjectResponse]:
    created_before = _parse_cursor(cursor)

    stmt = select(Project).where(Project.namespace_id == namespace_id)
    if created_before is not None:
        stmt = stmt.where(Project.created_at < created_before)

    stmt = stmt.order_by(Project.created_at.desc()).limit(limit + 1)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = rows[-1].created_at.isoformat() if has_more and rows else None

    total_stmt = select(func.count()).select_from(Project).where(Project.namespace_id == namespace_id)
    total = int((await db.execute(total_stmt)).scalar_one())

    return PaginatedResponse(
        items=[_format_project(project) for project in rows],
        total=total,
        cursor=next_cursor,
    )


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    body: UpdateProjectRequest,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> ProjectResponse:
    stmt = select(Project).where(
        Project.id == project_id,
        Project.namespace_id == namespace_id,
    )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    if body.name is not None:
        project.name = body.name
    if body.domain is not None:
        project.domain = body.domain
    if body.conflict_strategy is not None:
        project.conflict_strategy = body.conflict_strategy

    await db.commit()
    await db.refresh(project)
    return _format_project(project)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: str,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> None:
    stmt = select(Project).where(
        Project.id == project_id,
        Project.namespace_id == namespace_id,
    )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    await db.delete(project)
    await db.commit()
