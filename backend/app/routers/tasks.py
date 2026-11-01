from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import Membership, Project, Task
from ..schemas import PageOut, TaskIn, TaskUpdate
from ..serializers import task_out
from ..services import audit

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _project(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _validate_assignee(db: Session, company_id: str, user_id: Optional[str]) -> None:
    if not user_id:
        return
    membership = db.scalars(
        select(Membership).where(
            Membership.company_id == company_id,
            Membership.user_id == user_id,
            Membership.status == "active",
        )
    ).first()
    if membership is None:
        raise HTTPException(status_code=400, detail="Assignee is not an active team member")


@router.get("", response_model=PageOut)
def list_tasks(
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    assignee_id: Optional[str] = None,
    search: Optional[str] = None,
    overdue: Optional[bool] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("tasks.read")),
    db: Session = Depends(get_db),
):
    query = select(Task).where(Task.company_id == ctx.company.id)
    if project_id:
        query = query.where(Task.project_id == project_id)
    if status:
        query = query.where(Task.status == status)
    if assignee_id:
        query = query.where(Task.assignee_id == assignee_id)
    if search:
        query = query.where(
            or_(Task.title.ilike(f"%{search}%"), Task.description.ilike(f"%{search}%"))
        )
    if overdue:
        from datetime import date

        query = query.where(Task.due_date < date.today(), Task.status != "done")
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Task.due_date.is_(None), Task.due_date, Task.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[task_out(db, task) for task in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=dict, status_code=201)
def create_task(
    payload: TaskIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("tasks.write")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, payload.project_id)
    _validate_assignee(db, ctx.company.id, payload.assignee_id)
    data = payload.model_dump()
    progress = data.pop("progress")
    task = Task(company_id=ctx.company.id, created_by=ctx.user.id, progress=progress, **data)
    if task.status == "done":
        task.progress = 100
        task.completed_at = datetime.now(timezone.utc)
    db.add(task)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "task.created",
        "task",
        task.id,
        {"title": task.title, "project_id": task.project_id},
        client_ip(request),
    )
    db.commit()
    db.refresh(task)
    return task_out(db, task).model_dump()


@router.patch("/{task_id}", response_model=dict)
def update_task(
    task_id: str,
    payload: TaskUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("tasks.write")),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if task is None or task.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Task not found")
    changes = payload.model_dump(exclude_unset=True)
    if "assignee_id" in changes:
        _validate_assignee(db, ctx.company.id, changes["assignee_id"])
    for field, value in changes.items():
        setattr(task, field, value)
    if task.status == "done":
        task.progress = 100
        task.completed_at = task.completed_at or datetime.now(timezone.utc)
    else:
        task.completed_at = None
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "task.updated",
        "task",
        task.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(task)
    return task_out(db, task).model_dump()


@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("tasks.write")),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if task is None or task.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Task not found")
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "task.deleted",
        "task",
        task.id,
        {"title": task.title},
        client_ip(request),
    )
    db.delete(task)
    db.commit()
    return None
