from __future__ import annotations

import time
from datetime import date
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import (
    PlanActivity,
    PlanActivityCodeAssignment,
    PlanActivityCodeType,
    PlanActivityCodeValue,
    PlanCalendar,
    PlanCalendarException,
    PlanProjectSettings,
    PlanRelationship,
    PlanScheduleRun,
    PlanWbsNode,
    Project,
    utcnow,
)
from ..scheduling import (
    ActivityInput,
    CalendarSpec,
    RelationshipInput,
    ScheduleOptions,
    ScheduleResult,
    SchedulingError,
    run_cpm,
)

DEFAULT_WORKWEEK = [0, 1, 2, 3, 4]


def _data_date_for(project: Project) -> date:
    if project.start_date:
        return project.start_date
    return date.today()


def ensure_setup(db: Session, company_id: str, project: Project) -> Tuple[PlanProjectSettings, bool]:
    """Lazily create planning settings and a default calendar for a project."""
    changed = False
    settings = db.scalars(
        select(PlanProjectSettings).where(PlanProjectSettings.project_id == project.id)
    ).first()
    calendar = db.scalars(
        select(PlanCalendar)
        .where(PlanCalendar.project_id == project.id, PlanCalendar.is_default.is_(True))
        .order_by(PlanCalendar.created_at.asc())
    ).first()
    if calendar is None:
        calendar = db.scalars(
            select(PlanCalendar)
            .where(PlanCalendar.project_id == project.id)
            .order_by(PlanCalendar.created_at.asc())
        ).first()
    if calendar is None:
        calendar = PlanCalendar(
            company_id=company_id,
            project_id=project.id,
            name="Standard 5-day week",
            description="Monday to Friday, 8 hours per day",
            workweek=list(DEFAULT_WORKWEEK),
            hours_per_day=8.0,
            is_default=True,
        )
        db.add(calendar)
        db.flush()
        changed = True
    if settings is None:
        start = project.start_date or date.today()
        settings = PlanProjectSettings(
            company_id=company_id,
            project_id=project.id,
            schedule_start=start,
            data_date=start,
            must_finish_date=project.end_date,
            default_calendar_id=calendar.id,
        )
        db.add(settings)
        db.flush()
        changed = True
    elif not settings.default_calendar_id:
        settings.default_calendar_id = calendar.id
        changed = True
    return settings, changed


def calendar_specs(db: Session, company_id: str, project_id: str) -> Dict[str, CalendarSpec]:
    calendars = db.scalars(
        select(PlanCalendar).where(
            PlanCalendar.company_id == company_id, PlanCalendar.project_id == project_id
        )
    ).all()
    ids = [c.id for c in calendars]
    exceptions: Dict[str, Dict[date, bool]] = {cid: {} for cid in ids}
    if ids:
        rows = db.scalars(
            select(PlanCalendarException).where(PlanCalendarException.calendar_id.in_(ids))
        ).all()
        for row in rows:
            exceptions[row.calendar_id][row.exception_date] = bool(row.is_working)
    return {
        cal.id: CalendarSpec(
            id=cal.id,
            name=cal.name,
            workweek=set(cal.workweek or DEFAULT_WORKWEEK),
            exceptions=exceptions.get(cal.id, {}),
            hours_per_day=float(cal.hours_per_day or 8.0),
        )
        for cal in calendars
    }


def serialize_calendar(cal: PlanCalendar, exceptions: Optional[Iterable[PlanCalendarException]] = None) -> dict:
    rows = sorted(exceptions or [], key=lambda r: r.exception_date)
    return {
        "id": cal.id,
        "project_id": cal.project_id,
        "name": cal.name,
        "description": cal.description,
        "workweek": list(cal.workweek or DEFAULT_WORKWEEK),
        "hours_per_day": cal.hours_per_day,
        "is_default": bool(cal.is_default),
        "exceptions": [
            {
                "id": row.id,
                "exception_date": row.exception_date,
                "name": row.name,
                "is_working": bool(row.is_working),
                "hours": row.hours,
            }
            for row in rows
        ],
        "created_at": cal.created_at,
        "updated_at": cal.updated_at,
    }


def serialize_wbs(node: PlanWbsNode) -> dict:
    return {
        "id": node.id,
        "project_id": node.project_id,
        "parent_id": node.parent_id,
        "code": node.code,
        "name": node.name,
        "description": node.description,
        "sort_order": node.sort_order,
        "created_at": node.created_at,
        "updated_at": node.updated_at,
    }


def activity_dict(
    act: PlanActivity,
    wbs: Optional[PlanWbsNode] = None,
    calendar: Optional[PlanCalendar] = None,
) -> dict:
    return {
        "id": act.id,
        "project_id": act.project_id,
        "wbs_id": act.wbs_id,
        "wbs_code": wbs.code if wbs else "",
        "wbs_name": wbs.name if wbs else "",
        "calendar_id": act.calendar_id,
        "calendar_name": calendar.name if calendar else "",
        "code": act.code,
        "name": act.name,
        "description": act.description,
        "activity_type": act.activity_type,
        "duration_days": act.duration_days,
        "status": act.status,
        "constraint_type": act.constraint_type,
        "constraint_date": act.constraint_date,
        "priority": act.priority,
        "percent_complete": act.percent_complete,
        "actual_start": act.actual_start,
        "actual_finish": act.actual_finish,
        "remaining_duration": act.remaining_duration,
        "early_start": act.early_start,
        "early_finish": act.early_finish,
        "late_start": act.late_start,
        "late_finish": act.late_finish,
        "total_float": act.total_float,
        "free_float": act.free_float,
        "is_critical": bool(act.is_critical),
        "is_near_critical": bool(act.is_near_critical),
        "budgeted_cost": float(act.budgeted_cost or 0),
        "actual_cost": float(act.actual_cost or 0),
        "sort_order": act.sort_order,
        "created_at": act.created_at,
        "updated_at": act.updated_at,
    }


def activity_dicts(db: Session, project_id: str, activities: Optional[List[PlanActivity]] = None) -> List[dict]:
    if activities is None:
        activities = db.scalars(
            select(PlanActivity)
            .where(PlanActivity.project_id == project_id)
            .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
        ).all()
    wbs_map = {
        node.id: node
        for node in db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project_id)).all()
    }
    cal_map = {
        cal.id: cal
        for cal in db.scalars(select(PlanCalendar).where(PlanCalendar.project_id == project_id)).all()
    }
    return [activity_dict(act, wbs_map.get(act.wbs_id or ""), cal_map.get(act.calendar_id or "")) for act in activities]


def serialize_relationship(rel: PlanRelationship, act_map: Dict[str, PlanActivity]) -> dict:
    pred = act_map.get(rel.predecessor_id)
    succ = act_map.get(rel.successor_id)
    return {
        "id": rel.id,
        "project_id": rel.project_id,
        "predecessor_id": rel.predecessor_id,
        "predecessor_code": pred.code if pred else "",
        "predecessor_name": pred.name if pred else "",
        "successor_id": rel.successor_id,
        "successor_code": succ.code if succ else "",
        "successor_name": succ.name if succ else "",
        "rel_type": rel.rel_type,
        "lag_days": rel.lag_days,
        "lag_calendar_id": rel.lag_calendar_id,
        "is_driving": bool(rel.is_driving),
        "created_at": rel.created_at,
        "updated_at": rel.updated_at,
    }


def serialize_run(run: PlanScheduleRun, user_name: str = "") -> dict:
    return {
        "id": run.id,
        "project_id": run.project_id,
        "trigger": run.trigger,
        "schedule_revision": run.schedule_revision,
        "activity_count": run.activity_count,
        "relationship_count": run.relationship_count,
        "project_start": run.project_start,
        "project_finish": run.project_finish,
        "critical_count": run.critical_count,
        "negative_float_count": run.negative_float_count,
        "warning_count": run.warning_count,
        "warnings": run.warnings or [],
        "duration_ms": round(float(run.duration_ms or 0), 2),
        "created_by": run.created_by,
        "created_by_name": user_name,
        "created_at": run.created_at,
    }


def settings_dict(settings: PlanProjectSettings, calendar: Optional[PlanCalendar] = None) -> dict:
    return {
        "id": settings.id,
        "project_id": settings.project_id,
        "schedule_start": settings.schedule_start,
        "data_date": settings.data_date,
        "must_finish_date": settings.must_finish_date,
        "default_calendar_id": settings.default_calendar_id,
        "default_calendar_name": calendar.name if calendar else "",
        "critical_float_threshold": settings.critical_float_threshold,
        "near_critical_days": settings.near_critical_days,
        "schedule_revision": settings.schedule_revision,
        "last_scheduled_at": settings.last_scheduled_at,
    }


def build_schedule_inputs(
    db: Session, company_id: str, project_id: str
) -> Tuple[List[ActivityInput], List[RelationshipInput], Dict[str, CalendarSpec], Optional[PlanProjectSettings]]:
    settings = db.scalars(
        select(PlanProjectSettings).where(
            PlanProjectSettings.company_id == company_id,
            PlanProjectSettings.project_id == project_id,
        )
    ).first()
    calendars = calendar_specs(db, company_id, project_id)
    activities = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == company_id, PlanActivity.project_id == project_id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    relationships = db.scalars(
        select(PlanRelationship).where(
            PlanRelationship.company_id == company_id, PlanRelationship.project_id == project_id
        )
    ).all()
    act_inputs = [
        ActivityInput(
            id=act.id,
            duration_days=act.duration_days,
            calendar_id=act.calendar_id,
            activity_type=act.activity_type,
            status=act.status,
            constraint_type=act.constraint_type,
            constraint_date=act.constraint_date,
            percent_complete=float(act.percent_complete or 0),
            actual_start=act.actual_start,
            actual_finish=act.actual_finish,
            remaining_duration=act.remaining_duration,
            code=act.code,
            name=act.name,
        )
        for act in activities
    ]
    rel_inputs = [
        RelationshipInput(
            id=rel.id,
            predecessor_id=rel.predecessor_id,
            successor_id=rel.successor_id,
            rel_type=rel.rel_type,
            lag_days=rel.lag_days,
            lag_calendar_id=rel.lag_calendar_id,
        )
        for rel in relationships
    ]
    return act_inputs, rel_inputs, calendars, settings


def run_engine_for_project(
    db: Session, company_id: str, project_id: str, data: Optional[dict] = None
) -> Tuple[ScheduleResult, Optional[PlanProjectSettings], Dict[str, CalendarSpec]]:
    """Run CPM on an external or overlay snapshot without persisting."""
    act_inputs, rel_inputs, calendars, settings = build_schedule_inputs(db, company_id, project_id)
    default_cal_id = settings.default_calendar_id if settings else None
    if data is not None:
        act_inputs = data.get("activities", act_inputs)
        rel_inputs = data.get("relationships", rel_inputs)
        if data.get("calendars") is not None:
            calendars = data["calendars"]
        if data.get("default_calendar_id") is not None:
            default_cal_id = data["default_calendar_id"]
    project = db.get(Project, project_id)
    if settings is None:
        start = (project.start_date if project else None) or date.today()
        options = ScheduleOptions(schedule_start=start, data_date=start)
        default_cal_id = default_cal_id or (next(iter(calendars)) if calendars else None)
    else:
        options = ScheduleOptions(
            schedule_start=settings.schedule_start or (project.start_date if project else None) or date.today(),
            data_date=settings.data_date,
            must_finish_date=settings.must_finish_date,
            critical_float_threshold=settings.critical_float_threshold,
            near_critical_days=settings.near_critical_days,
        )
        if data is not None and data.get("options"):
            for key, value in data["options"].items():
                if hasattr(options, key) and value is not None:
                    setattr(options, key, value)
    # Filter relationships to activities that still exist (important for overlays).
    valid_ids = {a.id for a in act_inputs}
    rel_inputs = [r for r in rel_inputs if r.predecessor_id in valid_ids and r.successor_id in valid_ids]
    result = run_cpm(act_inputs, rel_inputs, calendars, options, default_cal_id)
    return result, settings, calendars


def schedule_project(
    db: Session,
    company_id: str,
    project_id: str,
    trigger: str = "manual",
    user_id: Optional[str] = None,
    create_run: bool = True,
) -> Tuple[ScheduleResult, PlanProjectSettings, Optional[PlanScheduleRun]]:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise SchedulingError("Project not found")
    settings, _changed = ensure_setup(db, company_id, project)
    db.flush()
    started = time.perf_counter()
    result, settings, _calendars = run_engine_for_project(db, company_id, project_id)
    if settings is None:  # defensive; ensure_setup above guarantees it
        settings, _ = ensure_setup(db, company_id, project)

    activities = db.scalars(
        select(PlanActivity).where(
            PlanActivity.company_id == company_id, PlanActivity.project_id == project_id
        )
    ).all()
    for act in activities:
        res = result.activities.get(act.id)
        if not res:
            continue
        act.early_start = res["early_start"]
        act.early_finish = res["early_finish"]
        act.late_start = res["late_start"]
        act.late_finish = res["late_finish"]
        act.total_float = res["total_float"]
        act.free_float = res["free_float"]
        act.is_critical = bool(res["is_critical"])
        act.is_near_critical = bool(res["is_near_critical"])
        act.remaining_duration = res["remaining_duration"]

    relationships = db.scalars(
        select(PlanRelationship).where(
            PlanRelationship.company_id == company_id, PlanRelationship.project_id == project_id
        )
    ).all()
    for rel in relationships:
        info = result.relationships.get(rel.id)
        rel.is_driving = bool(info and info.get("is_driving"))

    settings.schedule_revision = int(settings.schedule_revision or 0) + 1
    settings.last_scheduled_at = utcnow()
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    run: Optional[PlanScheduleRun] = None
    if create_run:
        run = PlanScheduleRun(
            company_id=company_id,
            project_id=project_id,
            trigger=trigger,
            schedule_revision=settings.schedule_revision,
            activity_count=len(activities),
            relationship_count=len(relationships),
            project_start=result.project_start,
            project_finish=result.project_finish,
            critical_count=result.critical_count,
            negative_float_count=result.negative_float_count,
            warning_count=len(result.warnings),
            warnings=result.warnings,
            duration_ms=round(elapsed_ms, 2),
            created_by=user_id,
        )
        db.add(run)
    db.flush()
    return result, settings, run


def project_or_404(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Project not found")
    return project


def activity_or_404(db: Session, company_id: str, activity_id: str) -> PlanActivity:
    act = db.get(PlanActivity, activity_id)
    if act is None or act.company_id != company_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Activity not found")
    return act


def next_activity_code(db: Session, project_id: str) -> str:
    existing = db.scalars(select(PlanActivity.code).where(PlanActivity.project_id == project_id)).all()
    largest = 0
    for code in existing:
        digits = "".join(ch for ch in str(code) if ch.isdigit())
        if digits:
            largest = max(largest, int(digits))
    nxt = largest + 1
    while True:
        candidate = f"A{nxt:04d}"
        if candidate not in set(existing):
            return candidate
        nxt += 1
