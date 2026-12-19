from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...database import get_db
from ...deps import CompanyContext, client_ip, require_permission
from ...models import (
    PlanActivity,
    PlanActivityCodeAssignment,
    PlanActivityCodeType,
    PlanActivityCodeValue,
    PlanBaseline,
    PlanCalendar,
    PlanCalendarException,
    PlanDelayEvent,
    PlanProjectSettings,
    PlanRelationship,
    PlanResource,
    PlanResourceAssignment,
    PlanScenario,
    PlanScheduleRun,
    PlanWbsNode,
    Project,
    User,
)
from ...planning_schemas import (
    ActivityIn,
    ActivityUpdate,
    BulkActivityUpdate,
    CalendarIn,
    CalendarUpdate,
    CodeTypeIn,
    CodeTypeUpdate,
    CodeValueIn,
    CodeValueUpdate,
    ProjectSettingsUpdate,
    RelationshipIn,
    RelationshipUpdate,
    WbsIn,
    WbsUpdate,
)
from ...services.planning import controls
from ...services.planning.core import (
    activity_dict,
    activity_dicts,
    calendar_specs,
    ensure_setup,
    next_activity_code,
    schedule_project,
    serialize_calendar,
    serialize_relationship,
    serialize_run,
    serialize_wbs,
    settings_dict,
)
from ...services.scheduling import SchedulingError
from . import router
from ._helpers import (
    activity_or_404_ctx,
    audit_record,
    calendar_or_404_ctx,
    project_or_404_ctx,
    reschedule,
    schedule_or_400,
)


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #
def _exceptions_map(db: Session, calendar_ids: List[str]) -> Dict[str, List[PlanCalendarException]]:
    if not calendar_ids:
        return {}
    rows = db.scalars(
        select(PlanCalendarException)
        .where(PlanCalendarException.calendar_id.in_(calendar_ids))
        .order_by(PlanCalendarException.exception_date.asc())
    ).all()
    out: Dict[str, List[PlanCalendarException]] = {cid: [] for cid in calendar_ids}
    for row in rows:
        out.setdefault(row.calendar_id, []).append(row)
    return out


def _enrich_activities(db: Session, project_id: str, items: List[dict]) -> List[dict]:
    if not items:
        return items
    ids = [item["id"] for item in items]
    act_rows = db.execute(
        select(
            PlanActivityCodeAssignment,
            PlanActivityCodeValue,
            PlanActivityCodeType,
        )
        .join(PlanActivityCodeValue, PlanActivityCodeValue.id == PlanActivityCodeAssignment.code_value_id)
        .join(PlanActivityCodeType, PlanActivityCodeType.id == PlanActivityCodeValue.code_type_id)
        .where(PlanActivityCodeAssignment.activity_id.in_(ids))
        .order_by(PlanActivityCodeType.name.asc(), PlanActivityCodeValue.sort_order.asc())
    ).all()
    codes: Dict[str, List[dict]] = {aid: [] for aid in ids}
    for assignment, value, ctype in act_rows:
        codes.setdefault(assignment.activity_id, []).append(
            {
                "assignment_id": assignment.id,
                "value_id": value.id,
                "code_type_id": ctype.id,
                "type_name": ctype.name,
                "value": value.value,
                "color": value.color,
            }
        )
    pred_counts: Dict[str, int] = {}
    succ_counts: Dict[str, int] = {}
    rels = db.execute(
        select(PlanRelationship.predecessor_id, PlanRelationship.successor_id).where(
            PlanRelationship.project_id == project_id
        )
    ).all()
    for pred_id, succ_id in rels:
        succ_counts[pred_id] = succ_counts.get(pred_id, 0) + 1
        pred_counts[succ_id] = pred_counts.get(succ_id, 0) + 1
    res_counts: Dict[str, int] = {}
    for aid, count in db.execute(
        select(PlanResourceAssignment.activity_id, func.count(PlanResourceAssignment.id))
        .where(PlanResourceAssignment.project_id == project_id)
        .group_by(PlanResourceAssignment.activity_id)
    ).all():
        res_counts[aid] = int(count)
    for item in items:
        aid = item["id"]
        item["code_values"] = codes.get(aid, [])
        item["predecessor_count"] = pred_counts.get(aid, 0)
        item["successor_count"] = succ_counts.get(aid, 0)
        item["resource_count"] = res_counts.get(aid, 0)
    return items


def _activity_payload(db: Session, project_id: str, act: PlanActivity) -> dict:
    item = activity_dicts(db, project_id, [act])[0]
    return _enrich_activities(db, project_id, [item])[0]


def _validate_project_refs(db: Session, ctx, project_id: str, wbs_id, calendar_id):
    if wbs_id:
        node = db.get(PlanWbsNode, wbs_id)
        if node is None or node.company_id != ctx.company.id or node.project_id != project_id:
            raise HTTPException(status_code=400, detail="WBS node does not belong to this project")
    if calendar_id:
        cal = db.get(PlanCalendar, calendar_id)
        if cal is None or cal.company_id != ctx.company.id or cal.project_id != project_id:
            raise HTTPException(status_code=400, detail="Calendar does not belong to this project")


def _set_code_assignments(db: Session, ctx, project_id: str, act: PlanActivity, value_ids: List[str]):
    existing = db.scalars(
        select(PlanActivityCodeAssignment).where(PlanActivityCodeAssignment.activity_id == act.id)
    ).all()
    for row in existing:
        db.delete(row)
    db.flush()
    seen = set()
    for vid in value_ids or []:
        if vid in seen:
            continue
        seen.add(vid)
        value = db.get(PlanActivityCodeValue, vid)
        if value is None or value.company_id != ctx.company.id:
            raise HTTPException(status_code=400, detail="Activity code value not found")
        ctype = db.get(PlanActivityCodeType, value.code_type_id)
        if ctype is None or ctype.project_id != project_id:
            raise HTTPException(status_code=400, detail="Activity code value belongs to another project")
        db.add(
            PlanActivityCodeAssignment(
                company_id=ctx.company.id, activity_id=act.id, code_value_id=vid
            )
        )


# --------------------------------------------------------------------------- #
# Calendars
# --------------------------------------------------------------------------- #
@router.get("/projects/{project_id}/calendars")
def list_calendars(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    _settings, changed = ensure_setup(db, ctx.company.id, project)
    if changed:
        db.commit()
    calendars = db.scalars(
        select(PlanCalendar)
        .where(PlanCalendar.company_id == ctx.company.id, PlanCalendar.project_id == project_id)
        .order_by(PlanCalendar.is_default.desc(), PlanCalendar.name.asc())
    ).all()
    exc = _exceptions_map(db, [c.id for c in calendars])
    usage = dict(
        db.execute(
            select(PlanActivity.calendar_id, func.count(PlanActivity.id))
            .where(PlanActivity.project_id == project_id, PlanActivity.calendar_id.is_not(None))
            .group_by(PlanActivity.calendar_id)
        ).all()
    )
    items = []
    for cal in calendars:
        item = serialize_calendar(cal, exc.get(cal.id, []))
        item["activity_count"] = int(usage.get(cal.id, 0))
        items.append(item)
    return {"items": items, "total": len(items)}


@router.post("/projects/{project_id}/calendars", status_code=201)
def create_calendar(
    project_id: str,
    payload: CalendarIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    ensure_setup(db, ctx.company.id, project)
    name = payload.name.strip()
    if db.scalars(
        select(PlanCalendar).where(PlanCalendar.project_id == project_id, PlanCalendar.name == name)
    ).first():
        raise HTTPException(status_code=409, detail="A calendar with that name already exists")
    if any(int(d) < 0 or int(d) > 6 for d in payload.workweek):
        raise HTTPException(status_code=400, detail="Weekdays must be between 0 (Monday) and 6 (Sunday)")
    workweek = sorted({int(d) for d in payload.workweek})
    if not workweek:
        raise HTTPException(status_code=400, detail="Select at least one working day")
    exc_dates = [row.exception_date for row in payload.exceptions]
    if len(exc_dates) != len(set(exc_dates)):
        raise HTTPException(status_code=400, detail="Each exception date can only appear once")
    cal = PlanCalendar(
        company_id=ctx.company.id,
        project_id=project_id,
        name=name,
        description=payload.description,
        workweek=workweek,
        hours_per_day=payload.hours_per_day,
        is_default=payload.is_default,
    )
    db.add(cal)
    db.flush()
    for row in payload.exceptions:
        db.add(
            PlanCalendarException(
                company_id=ctx.company.id,
                calendar_id=cal.id,
                exception_date=row.exception_date,
                name=row.name,
                is_working=row.is_working,
                hours=row.hours,
            )
        )
    if payload.is_default:
        _set_default_calendar(db, project_id, cal.id)
    db.flush()
    exceptions = _exceptions_map(db, [cal.id])
    if payload.is_default:
        # Existing activities inherit the project default calendar, so switching
        # it must recalculate the programme immediately.
        reschedule(
            db,
            ctx,
            project_id,
            "calendar_created",
            request,
            "planning.calendar_created",
            "calendar",
            cal.id,
            {"name": cal.name, "is_default": True},
        )
        return serialize_calendar(cal, exceptions.get(cal.id, []))
    audit_record(db, ctx, request, "planning.calendar_created", "calendar", cal.id, {"name": cal.name})
    db.commit()
    return serialize_calendar(cal, exceptions.get(cal.id, []))


def _set_default_calendar(db: Session, project_id: str, calendar_id: str) -> None:
    for cal in db.scalars(select(PlanCalendar).where(PlanCalendar.project_id == project_id)).all():
        cal.is_default = cal.id == calendar_id
    settings = db.scalars(
        select(PlanProjectSettings).where(PlanProjectSettings.project_id == project_id)
    ).first()
    if settings is not None:
        settings.default_calendar_id = calendar_id


@router.patch("/calendars/{calendar_id}")
def update_calendar(
    calendar_id: str,
    payload: CalendarUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    cal = calendar_or_404_ctx(db, ctx, calendar_id)
    has_exceptions = "exceptions" in payload.model_fields_set
    exceptions = payload.exceptions if has_exceptions else None
    data = payload.model_dump(exclude_unset=True)
    data.pop("exceptions", None)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        dup = db.scalars(
            select(PlanCalendar).where(
                PlanCalendar.project_id == cal.project_id,
                PlanCalendar.name == data["name"],
                PlanCalendar.id != cal.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="A calendar with that name already exists")
    if "workweek" in data and data["workweek"] is not None:
        if any(d < 0 or d > 6 for d in data["workweek"]):
            raise HTTPException(status_code=400, detail="Weekdays must be between 0 and 6")
        workweek = sorted({int(d) for d in data["workweek"]})
        if not workweek:
            raise HTTPException(status_code=400, detail="Select at least one working day")
        data["workweek"] = workweek
    make_default = data.pop("is_default", None)
    for key, value in data.items():
        setattr(cal, key, value)
    if make_default:
        _set_default_calendar(db, cal.project_id, cal.id)
    elif make_default is False and cal.is_default:
        raise HTTPException(status_code=400, detail="Set another calendar as default instead")
    if exceptions is not None:
        existing = db.scalars(
            select(PlanCalendarException).where(PlanCalendarException.calendar_id == cal.id)
        ).all()
        for row in existing:
            db.delete(row)
        db.flush()
        exc_dates = [row.exception_date for row in exceptions]
        if len(exc_dates) != len(set(exc_dates)):
            raise HTTPException(status_code=400, detail="Each exception date can only appear once")
        for row in exceptions:
            db.add(
                PlanCalendarException(
                    company_id=ctx.company.id,
                    calendar_id=cal.id,
                    exception_date=row.exception_date,
                    name=row.name,
                    is_working=row.is_working,
                    hours=row.hours,
                )
            )
    db.flush()
    if make_default:
        _settings, _ = ensure_setup(db, ctx.company.id, project_or_404_ctx(db, ctx, cal.project_id))
    reschedule(
        db,
        ctx,
        cal.project_id,
        "calendar_updated",
        request,
        "planning.calendar_updated",
        "calendar",
        cal.id,
        {"name": cal.name},
    )
    exc = _exceptions_map(db, [cal.id])
    return serialize_calendar(cal, exc.get(cal.id, []))


@router.delete("/calendars/{calendar_id}", status_code=204)
def delete_calendar(
    calendar_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    cal = calendar_or_404_ctx(db, ctx, calendar_id)
    if cal.is_default:
        raise HTTPException(status_code=400, detail="The default calendar cannot be deleted")
    project_id = cal.project_id
    count = db.scalar(
        select(func.count(PlanCalendar.id)).where(PlanCalendar.project_id == project_id)
    ) or 0
    if count <= 1:
        raise HTTPException(status_code=400, detail="A project must keep at least one calendar")
    for act in db.scalars(select(PlanActivity).where(PlanActivity.calendar_id == cal.id)).all():
        act.calendar_id = None
    name = cal.name
    db.delete(cal)
    db.flush()
    reschedule(
        db, ctx, project_id, "calendar_deleted", request,
        "planning.calendar_deleted", "calendar", calendar_id, {"name": name},
    )
    return None


# --------------------------------------------------------------------------- #
# Project settings
# --------------------------------------------------------------------------- #
@router.get("/projects/{project_id}/settings")
def get_settings(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, changed = ensure_setup(db, ctx.company.id, project)
    if changed:
        db.commit()
    cal = db.get(PlanCalendar, settings.default_calendar_id) if settings.default_calendar_id else None
    data = settings_dict(settings, cal)
    data["project_name"] = project.name
    data["project_code"] = project.code
    data["currency"] = project.currency
    return data


@router.patch("/projects/{project_id}/settings")
def update_settings(
    project_id: str,
    payload: ProjectSettingsUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, _ = ensure_setup(db, ctx.company.id, project)
    data = payload.model_dump(exclude_unset=True)
    if "default_calendar_id" in data and data["default_calendar_id"]:
        cal = calendar_or_404_ctx(db, ctx, data["default_calendar_id"])
        if cal.project_id != project_id:
            raise HTTPException(status_code=400, detail="Calendar does not belong to this project")
        _set_default_calendar(db, project_id, cal.id)
        data.pop("default_calendar_id")
    for key, value in data.items():
        setattr(settings, key, value)
    if settings.schedule_start and settings.data_date and settings.data_date < settings.schedule_start:
        raise HTTPException(status_code=400, detail="Data date cannot be earlier than the schedule start")
    db.flush()
    reschedule(
        db, ctx, project_id, "settings_updated", request,
        "planning.settings_updated", "project", project_id, {k: str(v) for k, v in data.items()},
    )
    cal = db.get(PlanCalendar, settings.default_calendar_id) if settings.default_calendar_id else None
    return settings_dict(settings, cal)


# --------------------------------------------------------------------------- #
# WBS
# --------------------------------------------------------------------------- #
def _wbs_payload(db: Session, project_id: str, nodes: List[PlanWbsNode]) -> List[dict]:
    acts = db.scalars(
        select(PlanActivity).where(PlanActivity.project_id == project_id)
    ).all()
    by_wbs: Dict[str, List[PlanActivity]] = {}
    for act in acts:
        if act.wbs_id:
            by_wbs.setdefault(act.wbs_id, []).append(act)
    items = []
    for node in nodes:
        item = serialize_wbs(node)
        rows = by_wbs.get(node.id, [])
        weights = [max(float(a.budgeted_cost or 0), float(a.duration_days or 0), 1.0) for a in rows]
        pct = (
            round(sum(float(a.percent_complete or 0) * w for a, w in zip(rows, weights)) / sum(weights), 1)
            if rows
            else 0.0
        )
        starts = [a.early_start for a in rows if a.early_start]
        finishes = [a.early_finish for a in rows if a.early_finish]
        item.update(
            {
                "activity_count": len(rows),
                "percent_complete": pct,
                "budgeted_cost": float(sum((a.budgeted_cost or 0) for a in rows)),
                "early_start": min(starts) if starts else None,
                "early_finish": max(finishes) if finishes else None,
                "critical_count": sum(1 for a in rows if a.is_critical),
            }
        )
        items.append(item)
    return items


@router.get("/projects/{project_id}/wbs")
def list_wbs(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    nodes = db.scalars(
        select(PlanWbsNode)
        .where(PlanWbsNode.company_id == ctx.company.id, PlanWbsNode.project_id == project_id)
        .order_by(PlanWbsNode.sort_order.asc(), PlanWbsNode.code.asc())
    ).all()
    items = _wbs_payload(db, project_id, nodes)
    # Build a nested tree plus rolled-up totals.
    by_parent: Dict[Optional[str], List[dict]] = {}
    for item in items:
        by_parent.setdefault(item["parent_id"], []).append(item)
    def rollup(item: dict) -> dict:
        children = [rollup(child) for child in by_parent.get(item["id"], [])]
        item["children"] = children
        if children:
            item["total_activity_count"] = item["activity_count"] + sum(c["total_activity_count"] for c in children)
            item["total_budgeted_cost"] = round(item["budgeted_cost"] + sum(c["total_budgeted_cost"] for c in children), 2)
            starts = [c["total_early_start"] for c in children if c.get("total_early_start")]
            finishes = [c["total_early_finish"] for c in children if c.get("total_early_finish")]
            item["total_early_start"] = min(starts + ([item["early_start"]] if item["early_start"] else [])) if (starts or item["early_start"]) else None
            item["total_early_finish"] = max(finishes + ([item["early_finish"]] if item["early_finish"] else [])) if (finishes or item["early_finish"]) else None
        else:
            item["total_activity_count"] = item["activity_count"]
            item["total_budgeted_cost"] = item["budgeted_cost"]
            item["total_early_start"] = item["early_start"]
            item["total_early_finish"] = item["early_finish"]
        return item
    tree = [rollup(item) for item in by_parent.get(None, [])]
    # Handle orphans defensively.
    known = {row["id"] for row in items}
    for item in items:
        if item["parent_id"] and item["parent_id"] not in known:
            tree.append(rollup(item))
    return {"items": [{k: v for k, v in row.items() if k != "children"} for row in items], "tree": tree}


def _next_wbs_code(db: Session, project_id: str, parent: Optional[PlanWbsNode]) -> str:
    existing = set(
        db.scalars(select(PlanWbsNode.code).where(PlanWbsNode.project_id == project_id)).all()
    )
    if parent:
        prefix = f"{parent.code}."
        siblings = db.scalars(
            select(PlanWbsNode).where(
                PlanWbsNode.project_id == project_id, PlanWbsNode.parent_id == parent.id
            )
        ).all()
        n = len(siblings) + 1
        while f"{prefix}{n}" in existing:
            n += 1
        return f"{prefix}{n}"
    n = len(
        db.scalars(
            select(PlanWbsNode).where(
                PlanWbsNode.project_id == project_id, PlanWbsNode.parent_id.is_(None)
            )
        ).all()
    ) + 1
    while str(n) in existing:
        n += 1
    return str(n)


@router.post("/projects/{project_id}/wbs", status_code=201)
def create_wbs(
    project_id: str,
    payload: WbsIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    parent = None
    if payload.parent_id:
        parent = db.get(PlanWbsNode, payload.parent_id)
        if parent is None or parent.company_id != ctx.company.id or parent.project_id != project_id:
            raise HTTPException(status_code=400, detail="Parent WBS node not found in this project")
    code = (payload.code or "").strip() or _next_wbs_code(db, project_id, parent)
    if db.scalars(
        select(PlanWbsNode).where(PlanWbsNode.project_id == project_id, PlanWbsNode.code == code)
    ).first():
        raise HTTPException(status_code=409, detail=f"WBS code '{code}' is already used in this project")
    node = PlanWbsNode(
        company_id=ctx.company.id,
        project_id=project_id,
        parent_id=payload.parent_id,
        code=code,
        name=payload.name.strip(),
        description=payload.description,
        sort_order=payload.sort_order if payload.sort_order is not None else 0,
    )
    db.add(node)
    db.flush()
    audit_record(db, ctx, request, "planning.wbs_created", "wbs", node.id, {"code": node.code, "name": node.name})
    db.commit()
    return _wbs_payload(db, project_id, [node])[0]


@router.patch("/wbs/{node_id}")
def update_wbs(
    node_id: str,
    payload: WbsUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    node = db.get(PlanWbsNode, node_id)
    if node is None or node.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="WBS node not found")
    data = payload.model_dump(exclude_unset=True)
    if "parent_id" in data and data["parent_id"] is not None:
        parent = db.get(PlanWbsNode, data["parent_id"])
        if parent is None or parent.company_id != ctx.company.id or parent.project_id != node.project_id:
            raise HTTPException(status_code=400, detail="Parent WBS node not found in this project")
        # prevent cycles in the WBS tree
        cursor = parent
        while cursor is not None:
            if cursor.id == node.id:
                raise HTTPException(status_code=400, detail="A WBS node cannot be moved under itself or its descendants")
            cursor = db.get(PlanWbsNode, cursor.parent_id) if cursor.parent_id else None
    if "code" in data and data["code"] and data["code"] != node.code:
        dup = db.scalars(
            select(PlanWbsNode).where(
                PlanWbsNode.project_id == node.project_id,
                PlanWbsNode.code == data["code"],
                PlanWbsNode.id != node.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="WBS code already exists in this project")
    for key, value in data.items():
        if value is None and key != "parent_id":
            continue
        setattr(node, key, value)
    db.flush()
    audit_record(db, ctx, request, "planning.wbs_updated", "wbs", node.id, {"code": node.code})
    db.commit()
    return _wbs_payload(db, node.project_id, [node])[0]


@router.delete("/wbs/{node_id}", status_code=204)
def delete_wbs(
    node_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    node = db.get(PlanWbsNode, node_id)
    if node is None or node.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="WBS node not found")
    children = db.scalar(
        select(func.count(PlanWbsNode.id)).where(PlanWbsNode.parent_id == node.id)
    ) or 0
    if children:
        raise HTTPException(status_code=400, detail="Delete or move the child WBS nodes first")
    acts = db.scalar(
        select(func.count(PlanActivity.id)).where(PlanActivity.wbs_id == node.id)
    ) or 0
    if acts:
        raise HTTPException(status_code=400, detail="Reassign the activities in this WBS node before deleting it")
    project_id = node.project_id
    audit_record(db, ctx, request, "planning.wbs_deleted", "wbs", node.id, {"code": node.code, "name": node.name})
    db.delete(node)
    db.commit()
    return None


# --------------------------------------------------------------------------- #
# Activity codes
# --------------------------------------------------------------------------- #
def _code_type_payload(db: Session, project_id: str) -> List[dict]:
    types = db.scalars(
        select(PlanActivityCodeType)
        .where(PlanActivityCodeType.project_id == project_id)
        .order_by(PlanActivityCodeType.name.asc())
    ).all()
    values = db.scalars(
        select(PlanActivityCodeValue)
        .join(PlanActivityCodeType, PlanActivityCodeType.id == PlanActivityCodeValue.code_type_id)
        .where(PlanActivityCodeType.project_id == project_id)
        .order_by(PlanActivityCodeValue.sort_order.asc(), PlanActivityCodeValue.value.asc())
    ).all()
    by_type: Dict[str, List[dict]] = {}
    for val in values:
        by_type.setdefault(val.code_type_id, []).append(
            {
                "id": val.id,
                "code_type_id": val.code_type_id,
                "value": val.value,
                "description": val.description,
                "color": val.color,
                "sort_order": val.sort_order,
            }
        )
    return [
        {
            "id": t.id,
            "project_id": t.project_id,
            "name": t.name,
            "description": t.description,
            "values": by_type.get(t.id, []),
            "created_at": t.created_at,
        }
        for t in types
    ]


@router.get("/projects/{project_id}/activity-codes")
def list_activity_codes(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    items = _code_type_payload(db, project_id)
    return {"items": items, "total": len(items)}


@router.post("/projects/{project_id}/activity-codes/types", status_code=201)
def create_code_type(
    project_id: str,
    payload: CodeTypeIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    name = payload.name.strip()
    if db.scalars(
        select(PlanActivityCodeType).where(
            PlanActivityCodeType.project_id == project_id, PlanActivityCodeType.name == name
        )
    ).first():
        raise HTTPException(status_code=409, detail="An activity code type with that name already exists")
    row = PlanActivityCodeType(
        company_id=ctx.company.id, project_id=project_id, name=name, description=payload.description
    )
    db.add(row)
    db.flush()
    audit_record(db, ctx, request, "planning.code_type_created", "activity_code_type", row.id, {"name": name})
    db.commit()
    return next(t for t in _code_type_payload(db, project_id) if t["id"] == row.id)


@router.patch("/activity-codes/types/{type_id}")
def update_code_type(
    type_id: str,
    payload: CodeTypeUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanActivityCodeType, type_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Activity code type not found")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        dup = db.scalars(
            select(PlanActivityCodeType).where(
                PlanActivityCodeType.project_id == row.project_id,
                PlanActivityCodeType.name == data["name"],
                PlanActivityCodeType.id != row.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="An activity code type with that name already exists")
    for key, value in data.items():
        if value is not None:
            setattr(row, key, value)
    db.flush()
    audit_record(db, ctx, request, "planning.code_type_updated", "activity_code_type", row.id)
    db.commit()
    return next(t for t in _code_type_payload(db, row.project_id) if t["id"] == row.id)


@router.delete("/activity-codes/types/{type_id}", status_code=204)
def delete_code_type(
    type_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanActivityCodeType, type_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Activity code type not found")
    values = db.scalars(
        select(PlanActivityCodeValue).where(PlanActivityCodeValue.code_type_id == row.id)
    ).all()
    value_ids = [v.id for v in values]
    if value_ids:
        assignments = db.scalars(
            select(PlanActivityCodeAssignment).where(
                PlanActivityCodeAssignment.code_value_id.in_(value_ids)
            )
        ).all()
        for a in assignments:
            db.delete(a)
        db.flush()
        for v in values:
            db.delete(v)
        db.flush()
    audit_record(db, ctx, request, "planning.code_type_deleted", "activity_code_type", row.id, {"name": row.name})
    db.delete(row)
    db.commit()
    return None


@router.post("/activity-codes/types/{type_id}/values", status_code=201)
def create_code_value(
    type_id: str,
    payload: CodeValueIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    ctype = db.get(PlanActivityCodeType, type_id)
    if ctype is None or ctype.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Activity code type not found")
    value = payload.value.strip()
    if db.scalars(
        select(PlanActivityCodeValue).where(
            PlanActivityCodeValue.code_type_id == ctype.id, PlanActivityCodeValue.value == value
        )
    ).first():
        raise HTTPException(status_code=409, detail="That code value already exists in this code type")
    row = PlanActivityCodeValue(
        company_id=ctx.company.id,
        code_type_id=ctype.id,
        value=value,
        description=payload.description,
        color=payload.color,
        sort_order=payload.sort_order,
    )
    db.add(row)
    db.flush()
    audit_record(db, ctx, request, "planning.code_value_created", "activity_code_value", row.id, {"value": value})
    db.commit()
    return {
        "id": row.id, "code_type_id": row.code_type_id, "value": row.value,
        "description": row.description, "color": row.color, "sort_order": row.sort_order,
    }


@router.patch("/activity-codes/values/{value_id}")
def update_code_value(
    value_id: str,
    payload: CodeValueUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanActivityCodeValue, value_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Activity code value not found")
    data = payload.model_dump(exclude_unset=True)
    if "value" in data and data["value"]:
        dup = db.scalars(
            select(PlanActivityCodeValue).where(
                PlanActivityCodeValue.code_type_id == row.code_type_id,
                PlanActivityCodeValue.value == data["value"],
                PlanActivityCodeValue.id != row.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="That code value already exists in this code type")
    for key, value in data.items():
        if value is not None:
            setattr(row, key, value)
    db.flush()
    audit_record(db, ctx, request, "planning.code_value_updated", "activity_code_value", row.id)
    db.commit()
    return {
        "id": row.id, "code_type_id": row.code_type_id, "value": row.value,
        "description": row.description, "color": row.color, "sort_order": row.sort_order,
    }


@router.delete("/activity-codes/values/{value_id}", status_code=204)
def delete_code_value(
    value_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanActivityCodeValue, value_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Activity code value not found")
    for a in db.scalars(
        select(PlanActivityCodeAssignment).where(PlanActivityCodeAssignment.code_value_id == row.id)
    ).all():
        db.delete(a)
    audit_record(db, ctx, request, "planning.code_value_deleted", "activity_code_value", row.id, {"value": row.value})
    db.delete(row)
    db.commit()
    return None


# --------------------------------------------------------------------------- #
# Activities
# --------------------------------------------------------------------------- #
@router.get("/projects/{project_id}/activities")
def list_activities(
    project_id: str,
    wbs_id: Optional[str] = None,
    status: Optional[str] = None,
    critical: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    query = select(PlanActivity).where(
        PlanActivity.company_id == ctx.company.id, PlanActivity.project_id == project_id
    )
    if wbs_id:
        query = query.where(PlanActivity.wbs_id == wbs_id)
    if status:
        query = query.where(PlanActivity.status == status)
    if critical is not None:
        query = query.where(PlanActivity.is_critical.is_(critical))
    if search:
        term = f"%{search.strip()}%"
        query = query.where(or_(PlanActivity.code.ilike(term), PlanActivity.name.ilike(term)))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = _enrich_activities(db, project_id, activity_dicts(db, project_id, rows))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/projects/{project_id}/activities", status_code=201)
def create_activity(
    project_id: str,
    payload: ActivityIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, _ = ensure_setup(db, ctx.company.id, project)
    _validate_project_refs(db, ctx, project_id, payload.wbs_id, payload.calendar_id)
    code = payload.code.strip() or next_activity_code(db, project_id)
    if db.scalars(
        select(PlanActivity).where(PlanActivity.project_id == project_id, PlanActivity.code == code)
    ).first():
        raise HTTPException(status_code=409, detail=f"Activity ID '{code}' is already used in this project")
    if payload.constraint_type and payload.constraint_type != "ALAP" and not payload.constraint_date:
        raise HTTPException(status_code=400, detail="A constraint date is required for this constraint type")
    duration = 0 if payload.activity_type == "milestone" else max(0, payload.duration_days)
    sort_order = payload.sort_order
    if sort_order is None:
        max_order = db.scalar(
            select(func.coalesce(func.max(PlanActivity.sort_order), 0)).where(
                PlanActivity.project_id == project_id
            )
        ) or 0
        sort_order = int(max_order) + 10
    act = PlanActivity(
        company_id=ctx.company.id,
        project_id=project_id,
        wbs_id=payload.wbs_id,
        calendar_id=payload.calendar_id or settings.default_calendar_id,
        code=code,
        name=payload.name.strip(),
        description=payload.description,
        activity_type=payload.activity_type,
        duration_days=duration,
        constraint_type=payload.constraint_type,
        constraint_date=payload.constraint_date,
        priority=payload.priority,
        budgeted_cost=payload.budgeted_cost,
        sort_order=sort_order,
        created_by=ctx.user.id,
    )
    db.add(act)
    db.flush()
    _set_code_assignments(db, ctx, project_id, act, payload.code_value_ids)
    reschedule(
        db, ctx, project_id, "activity_created", request,
        "planning.activity_created", "activity", act.id, {"code": act.code, "name": act.name},
    )
    return _activity_payload(db, project_id, act)


@router.post("/projects/{project_id}/activities/bulk")
def bulk_update_activities(
    project_id: str,
    payload: BulkActivityUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    data = payload.model_dump(exclude_unset=True)
    ids = data.pop("activity_ids")
    acts = db.scalars(
        select(PlanActivity).where(
            PlanActivity.company_id == ctx.company.id,
            PlanActivity.project_id == project_id,
            PlanActivity.id.in_(ids),
        )
    ).all()
    if len(acts) != len(set(ids)):
        raise HTTPException(status_code=404, detail="One or more activities were not found in this project")
    _validate_project_refs(db, ctx, project_id, data.get("wbs_id"), data.get("calendar_id"))
    for act in acts:
        for key, value in data.items():
            setattr(act, key, value)
    db.flush()
    reschedule(
        db, ctx, project_id, "activities_bulk_updated", request,
        "planning.activities_bulk_updated", "project", project_id,
        {"count": len(acts), "changes": {k: str(v) for k, v in data.items()}},
    )
    rows = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.id.in_(ids))
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    return {"items": _enrich_activities(db, project_id, activity_dicts(db, project_id, rows)), "updated": len(rows)}


@router.get("/activities/{activity_id}")
def get_activity(
    activity_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    act = activity_or_404_ctx(db, ctx, activity_id)
    return _activity_payload(db, act.project_id, act)


@router.patch("/activities/{activity_id}")
def update_activity(
    activity_id: str,
    payload: ActivityUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    act = activity_or_404_ctx(db, ctx, activity_id)
    data = payload.model_dump(exclude_unset=True)
    code_value_ids = data.pop("code_value_ids", None)
    if "code_value_ids" in payload.model_fields_set and code_value_ids is not None:
        pass
    if "wbs_id" in data:
        _validate_project_refs(db, ctx, act.project_id, data["wbs_id"], None)
    if "calendar_id" in data:
        _validate_project_refs(db, ctx, act.project_id, None, data["calendar_id"])
    if "code" in data and data["code"] is not None:
        dup = db.scalars(
            select(PlanActivity).where(
                PlanActivity.project_id == act.project_id,
                PlanActivity.code == data["code"],
                PlanActivity.id != act.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"Activity ID '{data['code']}' is already used in this project")
    # Constraint validation and clearing
    new_constraint_type = data.get("constraint_type", act.constraint_type)
    new_constraint_date = data.get("constraint_date", act.constraint_date)
    if "constraint_type" in data:
        if data["constraint_type"] is None:
            data["constraint_date"] = None
            new_constraint_type = None
            new_constraint_date = None
        elif data["constraint_type"] == "ALAP":
            if "constraint_date" not in data:
                data["constraint_date"] = None
            new_constraint_date = data.get("constraint_date")
        elif "constraint_date" not in data and new_constraint_date is None:
            raise HTTPException(status_code=400, detail="A constraint date is required for this constraint type")
    elif "constraint_date" in data:
        if data["constraint_date"] is not None and not new_constraint_type:
            raise HTTPException(status_code=400, detail="Choose a constraint type before setting a constraint date")
        if new_constraint_type and new_constraint_type != "ALAP" and data["constraint_date"] is None:
            raise HTTPException(status_code=400, detail="Constraint date cannot be cleared while a constraint is active")
    if new_constraint_type and new_constraint_type != "ALAP" and new_constraint_date is None:
        raise HTTPException(status_code=400, detail="A constraint date is required for this constraint type")
    new_type = data.get("activity_type", act.activity_type)
    if new_type == "milestone":
        data["duration_days"] = 0
        data["activity_type"] = "milestone"
        if "remaining_duration" not in data:
            data["remaining_duration"] = 0
    if "duration_days" in data and data["duration_days"] is not None and new_type != "milestone":
        data["duration_days"] = max(0, int(data["duration_days"]))
    if "status" in data:
        status = data["status"]
        if status == "completed":
            if "percent_complete" not in data:
                data["percent_complete"] = 100.0
            if "actual_finish" not in data and not act.actual_finish:
                data["actual_finish"] = date.today()
            if "actual_start" not in data and not act.actual_start:
                data["actual_start"] = data.get("actual_finish") or date.today()
            data["remaining_duration"] = 0
            if data.get("percent_complete") == 100.0:
                pass
        elif status == "in_progress":
            if "actual_start" not in data and not act.actual_start:
                data["actual_start"] = date.today()
            data["actual_finish"] = None
        elif status == "not_started":
            data["percent_complete"] = data.get("percent_complete", 0) or 0
            data["actual_start"] = None
            data["actual_finish"] = None
    if "percent_complete" in data and data["percent_complete"] is not None:
        pct = max(0.0, min(100.0, float(data["percent_complete"])))
        data["percent_complete"] = pct
        if "status" not in data:
            if pct >= 100 and act.status != "not_started" or pct >= 100:
                data["status"] = "completed"
                data["remaining_duration"] = 0
                data["actual_finish"] = data.get("actual_finish", act.actual_finish) or date.today()
                data["actual_start"] = data.get("actual_start", act.actual_start) or data["actual_finish"]
            elif pct > 0:
                data["status"] = "in_progress"
                data["actual_start"] = data.get("actual_start", act.actual_start) or date.today()
                data["actual_finish"] = None
            else:
                data["status"] = "not_started"
                data["actual_start"] = None
                data["actual_finish"] = None
    for key, value in data.items():
        setattr(act, key, value)
    if code_value_ids is not None and ("code_value_ids" in payload.model_fields_set):
        _set_code_assignments(db, ctx, act.project_id, act, code_value_ids)
    db.flush()
    reschedule(
        db, ctx, act.project_id, "activity_updated", request,
        "planning.activity_updated", "activity", act.id,
        {"code": act.code, "fields": sorted(data.keys())},
    )
    return _activity_payload(db, act.project_id, act)


@router.delete("/activities/{activity_id}", status_code=204)
def delete_activity(
    activity_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    act = activity_or_404_ctx(db, ctx, activity_id)
    project_id = act.project_id
    code, name = act.code, act.name
    # Remove child records that lack DB-level cascade in SQLite configurations.
    for model in (PlanActivityCodeAssignment, PlanResourceAssignment):
        for row in db.scalars(select(model).where(model.activity_id == act.id)).all():
            db.delete(row)
    from ...models import PlanCostAllocation, PlanProgressEntry, PlanDelayEventActivity

    for model in (PlanCostAllocation, PlanProgressEntry, PlanDelayEventActivity):
        for row in db.scalars(select(model).where(model.activity_id == act.id)).all():
            db.delete(row)
    for rel in db.scalars(
        select(PlanRelationship).where(
            or_(PlanRelationship.predecessor_id == act.id, PlanRelationship.successor_id == act.id)
        )
    ).all():
        db.delete(rel)
    db.flush()
    db.delete(act)
    db.flush()
    reschedule(
        db, ctx, project_id, "activity_deleted", request,
        "planning.activity_deleted", "activity", activity_id, {"code": code, "name": name},
    )
    return None


# --------------------------------------------------------------------------- #
# Relationships
# --------------------------------------------------------------------------- #
def _relationship_payloads(db: Session, project_id: str, rels: List[PlanRelationship] = None) -> List[dict]:
    if rels is None:
        rels = db.scalars(
            select(PlanRelationship)
            .where(PlanRelationship.project_id == project_id)
            .order_by(PlanRelationship.created_at.asc())
        ).all()
    acts = db.scalars(select(PlanActivity).where(PlanActivity.project_id == project_id)).all()
    act_map = {a.id: a for a in acts}
    return [serialize_relationship(rel, act_map) for rel in rels]


def _would_create_cycle(db: Session, project_id: str, predecessor_id: str, successor_id: str) -> bool:
    rows = db.execute(
        select(PlanRelationship.predecessor_id, PlanRelationship.successor_id).where(
            PlanRelationship.project_id == project_id
        )
    ).all()
    adj: Dict[str, List[str]] = {}
    for p, s in rows:
        adj.setdefault(p, []).append(s)
    stack = [successor_id]
    seen = set()
    while stack:
        node = stack.pop()
        if node == predecessor_id:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(adj.get(node, []))
    return False


@router.get("/projects/{project_id}/relationships")
def list_relationships(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    items = _relationship_payloads(db, project_id)
    return {"items": items, "total": len(items)}


@router.post("/projects/{project_id}/relationships", status_code=201)
def create_relationship(
    project_id: str,
    payload: RelationshipIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    pred = db.get(PlanActivity, payload.predecessor_id)
    succ = db.get(PlanActivity, payload.successor_id)
    if (
        pred is None or succ is None
        or pred.company_id != ctx.company.id or succ.company_id != ctx.company.id
        or pred.project_id != project_id or succ.project_id != project_id
    ):
        raise HTTPException(status_code=400, detail="Both activities must belong to this project")
    if pred.id == succ.id:
        raise HTTPException(status_code=400, detail="An activity cannot be its own predecessor")
    if payload.lag_calendar_id:
        cal = calendar_or_404_ctx(db, ctx, payload.lag_calendar_id)
        if cal.project_id != project_id:
            raise HTTPException(status_code=400, detail="Lag calendar must belong to this project")
    dup = db.scalars(
        select(PlanRelationship).where(
            PlanRelationship.predecessor_id == pred.id, PlanRelationship.successor_id == succ.id
        )
    ).first()
    if dup:
        raise HTTPException(status_code=409, detail="A relationship between these activities already exists")
    if _would_create_cycle(db, project_id, pred.id, succ.id):
        raise HTTPException(
            status_code=400,
            detail=f"Circular logic detected: adding {pred.code} → {succ.code} would create a loop",
        )
    rel = PlanRelationship(
        company_id=ctx.company.id,
        project_id=project_id,
        predecessor_id=pred.id,
        successor_id=succ.id,
        rel_type=payload.rel_type,
        lag_days=payload.lag_days,
        lag_calendar_id=payload.lag_calendar_id,
    )
    db.add(rel)
    db.flush()
    reschedule(
        db, ctx, project_id, "relationship_created", request,
        "planning.relationship_created", "relationship", rel.id,
        {"predecessor": pred.code, "successor": succ.code, "type": rel.rel_type, "lag": rel.lag_days},
    )
    return _relationship_payloads(db, project_id, [rel])[0]


@router.patch("/relationships/{relationship_id}")
def update_relationship(
    relationship_id: str,
    payload: RelationshipUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    rel = db.get(PlanRelationship, relationship_id)
    if rel is None or rel.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Relationship not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("lag_calendar_id"):
        cal = calendar_or_404_ctx(db, ctx, data["lag_calendar_id"])
        if cal.project_id != rel.project_id:
            raise HTTPException(status_code=400, detail="Lag calendar must belong to this project")
    for key, value in data.items():
        if key == "lag_calendar_id" or value is not None:
            setattr(rel, key, value)
    db.flush()
    reschedule(
        db, ctx, rel.project_id, "relationship_updated", request,
        "planning.relationship_updated", "relationship", rel.id, data,
    )
    return _relationship_payloads(db, rel.project_id, [rel])[0]


@router.delete("/relationships/{relationship_id}", status_code=204)
def delete_relationship(
    relationship_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    rel = db.get(PlanRelationship, relationship_id)
    if rel is None or rel.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Relationship not found")
    project_id = rel.project_id
    detail = {"id": rel.id, "predecessor_id": rel.predecessor_id, "successor_id": rel.successor_id}
    db.delete(rel)
    db.flush()
    reschedule(
        db, ctx, project_id, "relationship_deleted", request,
        "planning.relationship_deleted", "relationship", relationship_id, detail,
    )
    return None


# --------------------------------------------------------------------------- #
# Schedule runs, critical path, Gantt payload, dashboard overview
# --------------------------------------------------------------------------- #
@router.post("/projects/{project_id}/schedule")
def run_schedule(
    project_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    result, settings, run = schedule_or_400(db, ctx, project_id, "manual")
    audit_record(db, ctx, request, "planning.schedule_run", "project", project_id, {
        "revision": settings.schedule_revision,
        "activities": run.activity_count if run else 0,
        "warnings": len(result.warnings),
    })
    db.commit()
    cal = db.get(PlanCalendar, settings.default_calendar_id) if settings.default_calendar_id else None
    return {
        "project_id": project_id,
        "project_start": result.project_start,
        "project_finish": result.project_finish,
        "critical_count": result.critical_count,
        "near_critical_count": result.near_critical_count,
        "negative_float_count": result.negative_float_count,
        "warnings": result.warnings,
        "duration_ms": run.duration_ms if run else None,
        "settings": settings_dict(settings, cal),
        "run": serialize_run(run, ctx.user.full_name) if run else None,
    }


@router.get("/projects/{project_id}/schedule/runs")
def list_schedule_runs(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    runs = db.scalars(
        select(PlanScheduleRun)
        .where(PlanScheduleRun.project_id == project_id)
        .order_by(PlanScheduleRun.created_at.desc())
        .limit(limit)
    ).all()
    user_ids = {r.created_by for r in runs if r.created_by}
    names = {}
    if user_ids:
        names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
    return {
        "items": [serialize_run(r, names.get(r.created_by or "", "")) for r in runs],
        "total": len(runs),
    }


def _gantt_payload(db: Session, ctx, project_id: str) -> dict:
    project = project_or_404_ctx(db, ctx, project_id)
    settings, changed = ensure_setup(db, ctx.company.id, project)
    if changed:
        db.commit()
    calendars = db.scalars(
        select(PlanCalendar)
        .where(PlanCalendar.company_id == ctx.company.id, PlanCalendar.project_id == project_id)
        .order_by(PlanCalendar.is_default.desc(), PlanCalendar.name.asc())
    ).all()
    exc = _exceptions_map(db, [c.id for c in calendars])
    acts = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == ctx.company.id, PlanActivity.project_id == project_id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    items = _enrich_activities(db, project_id, activity_dicts(db, project_id, acts))
    rels = _relationship_payloads(db, project_id)
    baseline = controls.primary_baseline(db, ctx.company.id, project_id)
    baseline_rows = controls.snapshot_baseline(db, baseline) if baseline else []
    latest_run = db.scalars(
        select(PlanScheduleRun)
        .where(PlanScheduleRun.project_id == project_id)
        .order_by(PlanScheduleRun.created_at.desc())
    ).first()
    cal = db.get(PlanCalendar, settings.default_calendar_id) if settings.default_calendar_id else None
    return {
        "project": {
            "id": project.id,
            "code": project.code,
            "name": project.name,
            "currency": project.currency,
            "progress": project.progress,
            "start_date": project.start_date,
            "end_date": project.end_date,
        },
        "settings": settings_dict(settings, cal),
        "calendars": [serialize_calendar(c, exc.get(c.id, [])) for c in calendars],
        "activities": items,
        "relationships": rels,
        "baseline": controls.serialize_baseline(baseline, len(baseline_rows)) if baseline else None,
        "baseline_activities": [
            {
                "source_activity_id": row.source_activity_id,
                "code": row.code,
                "name": row.name,
                "start_date": row.start_date,
                "finish_date": row.finish_date,
                "duration_days": row.duration_days,
                "is_critical": bool(row.is_critical),
                "total_float": row.total_float,
                "budgeted_cost": float(row.budgeted_cost or 0),
            }
            for row in baseline_rows
        ],
        "warnings": latest_run.warnings if latest_run else [],
        "schedule_revision": settings.schedule_revision,
        "last_scheduled_at": settings.last_scheduled_at,
        "latest_run": serialize_run(latest_run) if latest_run else None,
    }


@router.get("/projects/{project_id}/gantt")
def get_gantt(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    return _gantt_payload(db, ctx, project_id)


@router.get("/projects/{project_id}/critical-path")
def get_critical_path(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, changed = ensure_setup(db, ctx.company.id, project)
    if changed:
        db.commit()
    acts = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == ctx.company.id, PlanActivity.project_id == project_id)
        .order_by(PlanActivity.early_start.asc(), PlanActivity.code.asc())
    ).all()
    items = _enrich_activities(db, project_id, activity_dicts(db, project_id, acts))
    critical = [item for item in items if item["is_critical"] and item["status"] != "completed"]
    near = [item for item in items if item["is_near_critical"]]
    rels = _relationship_payloads(db, project_id)
    driving = [rel for rel in rels if rel["is_driving"]]
    latest_run = db.scalars(
        select(PlanScheduleRun)
        .where(PlanScheduleRun.project_id == project_id)
        .order_by(PlanScheduleRun.created_at.desc())
    ).first()
    starts = [a.early_start for a in acts if a.early_start]
    finishes = [a.early_finish for a in acts if a.early_finish]
    return {
        "items": critical,
        "all_activities": items,
        "near_critical": near,
        "driving_relationships": driving,
        "relationships": rels,
        "summary": {
            "project_start": min(starts) if starts else None,
            "project_finish": max(finishes) if finishes else None,
            "critical_count": len(critical),
            "near_critical_count": len(near),
            "negative_float_count": sum(1 for a in acts if (a.total_float or 0) < 0 and a.status != "completed"),
            "warning_count": len(latest_run.warnings) if latest_run else 0,
            "warnings": latest_run.warnings if latest_run else [],
            "critical_float_threshold": settings.critical_float_threshold,
            "near_critical_days": settings.near_critical_days,
            "data_date": settings.data_date,
            "schedule_revision": settings.schedule_revision,
        },
    }


def _dashboard_overview(db: Session, ctx, project_id: str) -> dict:
    project = project_or_404_ctx(db, ctx, project_id)
    settings, changed = ensure_setup(db, ctx.company.id, project)
    if changed:
        db.commit()
    acts = db.scalars(
        select(PlanActivity).where(
            PlanActivity.company_id == ctx.company.id, PlanActivity.project_id == project_id
        )
    ).all()
    rel_count = db.scalar(
        select(func.count(PlanRelationship.id)).where(PlanRelationship.project_id == project_id)
    ) or 0
    latest_run = db.scalars(
        select(PlanScheduleRun)
        .where(PlanScheduleRun.project_id == project_id)
        .order_by(PlanScheduleRun.created_at.desc())
    ).first()
    baseline_count = db.scalar(
        select(func.count(PlanBaseline.id)).where(PlanBaseline.project_id == project_id)
    ) or 0
    primary = controls.primary_baseline(db, ctx.company.id, project_id)
    res_count = db.scalar(
        select(func.count(PlanResource.id)).where(PlanResource.project_id == project_id)
    ) or 0
    asg_count = db.scalar(
        select(func.count(PlanResourceAssignment.id)).where(PlanResourceAssignment.project_id == project_id)
    ) or 0
    delay_count = db.scalar(
        select(func.count(PlanDelayEvent.id)).where(
            PlanDelayEvent.project_id == project_id, PlanDelayEvent.status != "closed"
        )
    ) or 0
    scenario_count = db.scalar(
        select(func.count(PlanScenario.id)).where(PlanScenario.project_id == project_id)
    ) or 0
    starts = [a.early_start for a in acts if a.early_start]
    finishes = [a.early_finish for a in acts if a.early_finish]
    forecast_finish = max(finishes) if finishes else None
    try:
        evm = controls.evm_data(db, ctx.company.id, project, include_series=True)
    except Exception:
        evm = {
            "bac": 0, "pv": 0, "ev": 0, "ac": 0, "spi": 0, "cpi": 0,
            "eac": 0, "etc": 0, "vac": 0, "tcpi": 0, "series": [], "status": "no_data",
        }
    lookahead = controls.lookahead(db, ctx.company.id, project_id, weeks=2)
    milestones = [a for a in acts if a.activity_type == "milestone" or a.duration_days == 0]
    critical_next = sorted(
        [a for a in acts if a.is_critical and a.status != "completed" and a.early_start],
        key=lambda a: a.early_start,
    )[:8]
    return {
        "project": {
            "id": project.id, "code": project.code, "name": project.name,
            "currency": project.currency, "progress": project.progress,
            "status": project.status, "start_date": project.start_date, "end_date": project.end_date,
        },
        "settings": settings_dict(settings, db.get(PlanCalendar, settings.default_calendar_id) if settings.default_calendar_id else None),
        "metrics": {
            "activity_count": len(acts),
            "task_count": sum(1 for a in acts if a.activity_type != "milestone"),
            "milestone_count": len(milestones),
            "not_started_count": sum(1 for a in acts if a.status == "not_started"),
            "in_progress_count": sum(1 for a in acts if a.status == "in_progress"),
            "completed_count": sum(1 for a in acts if a.status == "completed"),
            "critical_count": sum(1 for a in acts if a.is_critical and a.status != "completed"),
            "near_critical_count": sum(1 for a in acts if a.is_near_critical),
            "negative_float_count": sum(1 for a in acts if (a.total_float or 0) < 0 and a.status != "completed"),
            "relationship_count": int(rel_count),
            "open_end_warnings": len(latest_run.warnings) if latest_run else 0,
            "baseline_count": int(baseline_count),
            "resource_count": int(res_count),
            "assignment_count": int(asg_count),
            "delay_count": int(delay_count),
            "scenario_count": int(scenario_count),
            "project_start": min(starts) if starts else None,
            "project_finish": forecast_finish,
            "must_finish_date": settings.must_finish_date,
            "schedule_revision": settings.schedule_revision,
            "last_scheduled_at": settings.last_scheduled_at,
            "physical_progress": round(
                sum(float(a.percent_complete or 0) for a in acts) / len(acts), 1
            ) if acts else 0.0,
        },
        "wbs": _wbs_payload(
            db, project_id,
            db.scalars(
                select(PlanWbsNode)
                .where(PlanWbsNode.project_id == project_id)
                .order_by(PlanWbsNode.sort_order.asc(), PlanWbsNode.code.asc())
            ).all(),
        ),
        "primary_baseline": controls.serialize_baseline(primary, 0) if primary else None,
        "latest_run": serialize_run(latest_run) if latest_run else None,
        "critical_next": activity_dicts(db, project_id, critical_next),
        "upcoming_milestones": [
            {
                "id": a.id, "code": a.code, "name": a.name,
                "early_start": a.early_start, "status": a.status, "percent_complete": a.percent_complete,
            }
            for a in sorted(milestones, key=lambda m: (m.early_start or date.max))[:6]
        ],
        "lookahead": lookahead,
        "evm": evm,
        "recent_runs": [
            serialize_run(r)
            for r in db.scalars(
                select(PlanScheduleRun)
                .where(PlanScheduleRun.project_id == project_id)
                .order_by(PlanScheduleRun.created_at.desc())
                .limit(5)
            ).all()
        ],
    }


@router.get("/projects/{project_id}/overview")
def get_overview(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    return _dashboard_overview(db, ctx, project_id)


@router.get("/overview")
def portfolio_overview(
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    projects = db.scalars(
        select(Project).where(Project.company_id == ctx.company.id).order_by(Project.name.asc())
    ).all()
    rows = []
    for project in projects:
        settings = db.scalars(
            select(PlanProjectSettings).where(PlanProjectSettings.project_id == project.id)
        ).first()
        if settings is None:
            continue
        acts = db.scalars(select(PlanActivity).where(PlanActivity.project_id == project.id)).all()
        finishes = [a.early_finish for a in acts if a.early_finish]
        rows.append(
            {
                "project_id": project.id,
                "project_code": project.code,
                "project_name": project.name,
                "currency": project.currency,
                "status": project.status,
                "activity_count": len(acts),
                "critical_count": sum(1 for a in acts if a.is_critical and a.status != "completed"),
                "completed_count": sum(1 for a in acts if a.status == "completed"),
                "percent_complete": round(sum(float(a.percent_complete or 0) for a in acts) / len(acts), 1) if acts else 0.0,
                "project_start": min([a.early_start for a in acts if a.early_start], default=None),
                "project_finish": max(finishes) if finishes else None,
                "data_date": settings.data_date,
                "schedule_revision": settings.schedule_revision,
                "last_scheduled_at": settings.last_scheduled_at,
            }
        )
    return {"items": rows, "total": len(rows)}
