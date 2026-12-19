from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from ...models import PlanActivity, PlanCalendar, Project
from ...services import audit
from ...services.scheduling import SchedulingError
from ...services.planning.core import ensure_setup, project_or_404, schedule_project
from ...deps import client_ip


def project_or_404_ctx(db: Session, ctx, project_id: str) -> Project:
    return project_or_404(db, ctx.company.id, project_id)


def activity_or_404_ctx(db: Session, ctx, activity_id: str) -> PlanActivity:
    act = db.get(PlanActivity, activity_id)
    if act is None or act.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Activity not found")
    return act


def calendar_or_404_ctx(db: Session, ctx, calendar_id: str) -> PlanCalendar:
    cal = db.get(PlanCalendar, calendar_id)
    if cal is None or cal.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Calendar not found")
    return cal


def audit_record(
    db: Session,
    ctx,
    request: Request,
    action: str,
    entity_type: str,
    entity_id: Optional[str],
    detail: Optional[dict] = None,
):
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        action,
        entity_type,
        entity_id,
        detail or {},
        client_ip(request),
    )


def reschedule(
    db: Session,
    ctx,
    project_id: str,
    trigger: str,
    request: Optional[Request] = None,
    action: Optional[str] = None,
    entity_type: str = "",
    entity_id: Optional[str] = None,
    detail: Optional[dict] = None,
    commit: bool = True,
):
    try:
        result, settings, run = schedule_project(
            db, ctx.company.id, project_id, trigger=trigger, user_id=ctx.user.id
        )
    except SchedulingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    if action and request is not None:
        audit_record(db, ctx, request, action, entity_type, entity_id, detail)
    if commit:
        db.commit()
    return result, settings, run


def schedule_or_400(db: Session, ctx, project_id: str, trigger: str = "manual"):
    try:
        result, settings, run = schedule_project(
            db, ctx.company.id, project_id, trigger=trigger, user_id=ctx.user.id
        )
    except SchedulingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result, settings, run
