from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import Body, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...database import get_db
from ...deps import CompanyContext, require_permission
from ...models import (
    Budget,
    BudgetItem,
    PlanActivity,
    PlanBaseline,
    PlanBaselineActivity,
    PlanBaselineRelationship,
    PlanCostAllocation,
    PlanDelayEvent,
    PlanEvmSnapshot,
    PlanProgressEntry,
    PlanProgressUpdate,
    PlanResource,
    PlanResourceAssignment,
    Project,
    utcnow,
)
from ...planning_schemas import (
    AssignmentIn,
    AssignmentUpdate,
    BaselineIn,
    BaselineUpdate,
    CostAllocationIn,
    CostAllocationUpdate,
    EvmSnapshotIn,
    ProgressUpdateIn,
    ProgressUpdatePatch,
    ResourceIn,
    ResourceUpdate,
    ReviewIn,
)
from ...services.planning import controls
from ...services.planning.core import ensure_setup, schedule_project, serialize_run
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


# =========================================================================== #
# Baselines
# =========================================================================== #
def _baseline_or_404(db: Session, ctx, baseline_id: str) -> PlanBaseline:
    row = db.get(PlanBaseline, baseline_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Baseline not found")
    return row


@router.get("/projects/{project_id}/baselines")
def list_baselines(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    rows = db.scalars(
        select(PlanBaseline)
        .where(PlanBaseline.company_id == ctx.company.id, PlanBaseline.project_id == project_id)
        .order_by(PlanBaseline.is_primary.desc(), PlanBaseline.created_at.desc())
    ).all()
    counts = {}
    if rows:
        counts = dict(
            db.execute(
                select(PlanBaselineActivity.baseline_id, func.count(PlanBaselineActivity.id))
                .where(PlanBaselineActivity.baseline_id.in_([r.id for r in rows]))
                .group_by(PlanBaselineActivity.baseline_id)
            ).all()
        )
    items = [controls.serialize_baseline(r, int(counts.get(r.id, 0))) for r in rows]
    primary = controls.primary_baseline(db, ctx.company.id, project_id)
    return {
        "items": items,
        "total": len(items),
        "primary_baseline_id": primary.id if primary else None,
    }


@router.post("/projects/{project_id}/baselines", status_code=201)
def create_baseline_endpoint(
    project_id: str,
    payload: BaselineIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.baseline")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    clean_name = payload.name.strip()
    if db.scalars(
        select(PlanBaseline).where(
            PlanBaseline.project_id == project_id, PlanBaseline.name == clean_name
        )
    ).first():
        raise HTTPException(status_code=409, detail="A baseline with that name already exists")
    try:
        baseline = controls.create_baseline(
            db, ctx.company.id, project_id, clean_name, payload.description, ctx.user.id
        )
    except SchedulingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    audit_record(
        db, ctx, request, "planning.baseline_created", "baseline", baseline.id,
        {"name": baseline.name, "project_finish": str(baseline.project_finish)},
    )
    db.commit()
    return controls.serialize_baseline(baseline, len(controls.snapshot_baseline(db, baseline)))


@router.get("/baselines/{baseline_id}")
def get_baseline(
    baseline_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    rows = controls.snapshot_baseline(db, baseline)
    rel_count = db.scalar(
        select(func.count(PlanBaselineRelationship.id)).where(
            PlanBaselineRelationship.baseline_id == baseline.id
        )
    ) or 0
    return {
        "baseline": controls.serialize_baseline(baseline, len(rows)),
        "activities": [
            {
                "id": r.id,
                "source_activity_id": r.source_activity_id,
                "code": r.code,
                "name": r.name,
                "wbs_code": r.wbs_code,
                "wbs_name": r.wbs_name,
                "duration_days": r.duration_days,
                "start_date": r.start_date,
                "finish_date": r.finish_date,
                "total_float": r.total_float,
                "is_critical": bool(r.is_critical),
                "budgeted_cost": float(r.budgeted_cost or 0),
                "percent_complete": r.percent_complete,
            }
            for r in rows
        ],
        "relationship_count": int(rel_count),
    }


@router.patch("/baselines/{baseline_id}")
def update_baseline(
    baseline_id: str,
    payload: BaselineUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.baseline")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    if baseline.status == "approved":
        raise HTTPException(
            status_code=409,
            detail="Approved baselines are immutable. Create a new baseline to capture changes.",
        )
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        dup = db.scalars(
            select(PlanBaseline).where(
                PlanBaseline.project_id == baseline.project_id,
                PlanBaseline.name == data["name"],
                PlanBaseline.id != baseline.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="A baseline with that name already exists")
    for key, value in data.items():
        if value is not None:
            setattr(baseline, key, value)
    audit_record(db, ctx, request, "planning.baseline_updated", "baseline", baseline.id, data)
    db.commit()
    return controls.serialize_baseline(baseline, len(controls.snapshot_baseline(db, baseline)))


@router.delete("/baselines/{baseline_id}", status_code=204)
def delete_baseline(
    baseline_id: str,
    request: Request,
    authorize: bool = Query(default=False),
    ctx: CompanyContext = Depends(require_permission("planning.baseline")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    if baseline.status == "approved":
        if not authorize or ctx.role not in ("owner", "admin"):
            raise HTTPException(
                status_code=409,
                detail="Approved baselines cannot be deleted without owner/admin authorization (authorize=true).",
            )
    baseline_id_value = baseline.id
    detail = {"name": baseline.name, "status": baseline.status, "authorized": authorize}
    for model in (PlanBaselineActivity, PlanBaselineRelationship):
        for row in db.scalars(select(model).where(model.baseline_id == baseline.id)).all():
            db.delete(row)
    db.flush()
    db.delete(baseline)
    audit_record(
        db, ctx, request,
        "planning.baseline_authorized_deleted" if authorize else "planning.baseline_deleted",
        "baseline", baseline_id_value, detail,
    )
    db.commit()
    return None


@router.post("/baselines/{baseline_id}/approve")
def approve_baseline(
    baseline_id: str,
    request: Request,
    payload: Optional[ReviewIn] = Body(default=None),
    ctx: CompanyContext = Depends(require_permission("planning.approve")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    if baseline.status == "approved":
        raise HTTPException(status_code=409, detail="Baseline is already approved")
    if baseline.status not in ("draft", "rejected"):
        raise HTTPException(status_code=400, detail="Only draft baselines can be approved")
    baseline.status = "approved"
    baseline.approved_by = ctx.user.id
    baseline.approved_at = utcnow()
    baseline.rejection_reason = ""
    existing_primary = db.scalars(
        select(PlanBaseline).where(
            PlanBaseline.project_id == baseline.project_id,
            PlanBaseline.status == "approved",
            PlanBaseline.is_primary.is_(True),
            PlanBaseline.id != baseline.id,
        )
    ).all()
    if not existing_primary:
        baseline.is_primary = True
    audit_record(
        db, ctx, request, "planning.baseline_approved", "baseline", baseline.id,
        {"name": baseline.name, "note": (payload.comment if payload else "")},
    )
    db.commit()
    return controls.serialize_baseline(baseline, len(controls.snapshot_baseline(db, baseline)))


@router.post("/baselines/{baseline_id}/reject")
def reject_baseline(
    baseline_id: str,
    payload: ReviewIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.approve")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    if baseline.status == "approved":
        raise HTTPException(status_code=409, detail="Approved baselines are immutable and cannot be rejected")
    if baseline.status != "draft":
        raise HTTPException(status_code=400, detail="Only draft baselines can be rejected")
    baseline.status = "rejected"
    baseline.rejection_reason = payload.comment
    audit_record(db, ctx, request, "planning.baseline_rejected", "baseline", baseline.id, {"comment": payload.comment})
    db.commit()
    return controls.serialize_baseline(baseline, len(controls.snapshot_baseline(db, baseline)))


@router.post("/baselines/{baseline_id}/set-primary")
def set_primary_baseline(
    baseline_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.baseline")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    if baseline.status != "approved":
        raise HTTPException(status_code=400, detail="Only approved baselines can be the primary baseline")
    for row in db.scalars(
        select(PlanBaseline).where(PlanBaseline.project_id == baseline.project_id)
    ).all():
        row.is_primary = row.id == baseline.id
    audit_record(db, ctx, request, "planning.baseline_primary_changed", "baseline", baseline.id, {"name": baseline.name})
    db.commit()
    return controls.serialize_baseline(baseline, len(controls.snapshot_baseline(db, baseline)))


@router.get("/baselines/{baseline_id}/compare")
def compare_baseline_endpoint(
    baseline_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    baseline = _baseline_or_404(db, ctx, baseline_id)
    project = db.get(Project, baseline.project_id)
    if project is None or project.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Project not found")
    return controls.compare_baseline(db, ctx.company.id, project, baseline)


# =========================================================================== #
# Progress updates
# =========================================================================== #
def _progress_or_404(db: Session, ctx, update_id: str) -> PlanProgressUpdate:
    row = db.get(PlanProgressUpdate, update_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Progress update not found")
    return row


def _replace_progress_entries(db: Session, ctx, update: PlanProgressUpdate, entries):
    existing = db.scalars(
        select(PlanProgressEntry).where(PlanProgressEntry.update_id == update.id)
    ).all()
    for row in existing:
        db.delete(row)
    db.flush()
    seen = set()
    for entry in entries:
        if entry.activity_id in seen:
            raise HTTPException(status_code=400, detail="Each activity can only appear once in a progress update")
        seen.add(entry.activity_id)
        act = activity_or_404_ctx(db, ctx, entry.activity_id)
        if act.project_id != update.project_id:
            raise HTTPException(status_code=400, detail="All progress entries must reference activities in this project")
        db.add(
            PlanProgressEntry(
                company_id=ctx.company.id,
                update_id=update.id,
                activity_id=entry.activity_id,
                percent_complete=entry.percent_complete,
                actual_start=entry.actual_start,
                actual_finish=entry.actual_finish,
                remaining_duration=entry.remaining_duration,
                notes=entry.notes,
            )
        )


@router.get("/projects/{project_id}/progress-updates")
def list_progress_updates(
    project_id: str,
    status: Optional[str] = None,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    query = select(PlanProgressUpdate).where(
        PlanProgressUpdate.company_id == ctx.company.id,
        PlanProgressUpdate.project_id == project_id,
    )
    if status:
        query = query.where(PlanProgressUpdate.status == status)
    rows = db.scalars(
        query.order_by(PlanProgressUpdate.period_date.desc(), PlanProgressUpdate.created_at.desc())
    ).all()
    return {"items": [controls.serialize_progress_update(db, row, include_entries=False) for row in rows], "total": len(rows)}


@router.post("/projects/{project_id}/progress-updates", status_code=201)
def create_progress_update(
    project_id: str,
    payload: ProgressUpdateIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.progress")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    update = PlanProgressUpdate(
        company_id=ctx.company.id,
        project_id=project_id,
        period_type=payload.period_type,
        period_date=payload.period_date,
        title=payload.title.strip() or f"{payload.period_type.title()} update — {payload.period_date.isoformat()}",
        notes=payload.notes,
        status="draft",
        created_by=ctx.user.id,
    )
    db.add(update)
    db.flush()
    if payload.entries:
        _replace_progress_entries(db, ctx, update, payload.entries)
    db.flush()
    audit_record(
        db, ctx, request, "planning.progress_update_created", "progress_update", update.id,
        {"period_date": str(update.period_date), "entries": len(payload.entries)},
    )
    db.commit()
    return controls.serialize_progress_update(db, update, include_entries=True)


@router.get("/progress-updates/{update_id}")
def get_progress_update(
    update_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    update = _progress_or_404(db, ctx, update_id)
    data = controls.serialize_progress_update(db, update, include_entries=True)
    entries = data["entries"]
    if entries:
        acts = db.scalars(
            select(PlanActivity).where(PlanActivity.id.in_([e["activity_id"] for e in entries]))
        ).all()
        amap = {a.id: a for a in acts}
        for entry in entries:
            a = amap.get(entry["activity_id"])
            entry["activity_code"] = a.code if a else ""
            entry["activity_name"] = a.name if a else ""
            entry["planned_duration"] = a.duration_days if a else 0
            entry["current_percent_complete"] = a.percent_complete if a else 0
            entry["current_status"] = a.status if a else ""
    return data


@router.patch("/progress-updates/{update_id}")
def update_progress_update(
    update_id: str,
    payload: ProgressUpdatePatch,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.progress")),
    db: Session = Depends(get_db),
):
    update = _progress_or_404(db, ctx, update_id)
    if update.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected updates can be edited")
    data = payload.model_dump(exclude_unset=True)
    entries = data.pop("entries", None)
    for key, value in data.items():
        if value is not None:
            setattr(update, key, value)
    if update.status == "rejected":
        update.status = "draft"
        update.review_comment = ""
    if entries is not None:
        _replace_progress_entries(db, ctx, update, payload.entries or [])
    db.flush()
    audit_record(db, ctx, request, "planning.progress_update_updated", "progress_update", update.id)
    db.commit()
    return controls.serialize_progress_update(db, update, include_entries=True)


@router.delete("/progress-updates/{update_id}", status_code=204)
def delete_progress_update(
    update_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.progress")),
    db: Session = Depends(get_db),
):
    update = _progress_or_404(db, ctx, update_id)
    if update.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected updates can be deleted")
    for row in db.scalars(select(PlanProgressEntry).where(PlanProgressEntry.update_id == update.id)).all():
        db.delete(row)
    db.flush()
    audit_record(db, ctx, request, "planning.progress_update_deleted", "progress_update", update.id)
    db.delete(update)
    db.commit()
    return None


@router.post("/progress-updates/{update_id}/submit")
def submit_progress_update(
    update_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.progress")),
    db: Session = Depends(get_db),
):
    update = _progress_or_404(db, ctx, update_id)
    if update.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected updates can be submitted")
    count = db.scalar(select(func.count(PlanProgressEntry.id)).where(PlanProgressEntry.update_id == update.id)) or 0
    if count == 0:
        raise HTTPException(status_code=400, detail="Add at least one activity progress entry before submitting")
    update.status = "submitted"
    update.submitted_by = ctx.user.id
    update.submitted_at = utcnow()
    audit_record(db, ctx, request, "planning.progress_update_submitted", "progress_update", update.id, {"entries": count})
    db.commit()
    return controls.serialize_progress_update(db, update, include_entries=True)


@router.post("/progress-updates/{update_id}/approve")
def approve_progress_update(
    update_id: str,
    request: Request,
    payload: Optional[ReviewIn] = Body(default=None),
    ctx: CompanyContext = Depends(require_permission("planning.approve")),
    db: Session = Depends(get_db),
):
    update = _progress_or_404(db, ctx, update_id)
    if update.status != "submitted":
        raise HTTPException(status_code=409, detail="Only submitted progress updates can be approved")
    update.reviewed_by = ctx.user.id
    update.reviewed_at = utcnow()
    update.review_comment = payload.comment if payload else ""
    controls.apply_progress_update(db, update)
    db.flush()
    result, _settings, _run = reschedule(
        db, ctx, update.project_id, "progress_approved", request,
        "planning.progress_update_approved", "progress_update", update.id,
        {"comment": update.review_comment},
    )
    return {"update": controls.serialize_progress_update(db, update, include_entries=True), "schedule": {
        "project_finish": result.project_finish, "critical_count": result.critical_count,
        "negative_float_count": result.negative_float_count, "warnings": result.warnings[:20],
    }}


@router.post("/progress-updates/{update_id}/reject")
def reject_progress_update(
    update_id: str,
    payload: ReviewIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.approve")),
    db: Session = Depends(get_db),
):
    update = _progress_or_404(db, ctx, update_id)
    if update.status != "submitted":
        raise HTTPException(status_code=409, detail="Only submitted progress updates can be rejected")
    update.status = "rejected"
    update.reviewed_by = ctx.user.id
    update.reviewed_at = utcnow()
    update.review_comment = payload.comment
    audit_record(db, ctx, request, "planning.progress_update_rejected", "progress_update", update.id, {"comment": payload.comment})
    db.commit()
    return controls.serialize_progress_update(db, update, include_entries=True)


@router.get("/projects/{project_id}/lookahead")
def get_lookahead(
    project_id: str,
    weeks: int = Query(default=2, ge=1, le=16),
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    return controls.lookahead(db, ctx.company.id, project_id, weeks=weeks)


# =========================================================================== #
# Resources, assignments, histogram, levelling
# =========================================================================== #
def _resource_or_404(db: Session, ctx, resource_id: str) -> PlanResource:
    row = db.get(PlanResource, resource_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Resource not found")
    return row


@router.get("/projects/{project_id}/resources")
def list_resources(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    rows = db.scalars(
        select(PlanResource)
        .where(PlanResource.company_id == ctx.company.id, PlanResource.project_id == project_id)
        .order_by(PlanResource.resource_type.asc(), PlanResource.name.asc())
    ).all()
    counts = dict(
        db.execute(
            select(PlanResourceAssignment.resource_id, func.count(PlanResourceAssignment.id))
            .where(PlanResourceAssignment.project_id == project_id)
            .group_by(PlanResourceAssignment.resource_id)
        ).all()
    )
    return {"items": [controls.serialize_resource(r, int(counts.get(r.id, 0))) for r in rows], "total": len(rows)}


@router.post("/projects/{project_id}/resources", status_code=201)
def create_resource(
    project_id: str,
    payload: ResourceIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    code = payload.code.strip()
    if db.scalars(
        select(PlanResource).where(PlanResource.project_id == project_id, PlanResource.code == code)
    ).first():
        raise HTTPException(status_code=409, detail="A resource with that code already exists in this project")
    if payload.calendar_id:
        cal = calendar_or_404_ctx(db, ctx, payload.calendar_id)
        if cal.project_id != project_id:
            raise HTTPException(status_code=400, detail="Calendar must belong to this project")
    row = PlanResource(
        company_id=ctx.company.id, project_id=project_id, code=code, name=payload.name.strip(),
        resource_type=payload.resource_type, unit=payload.unit, standard_rate=payload.standard_rate,
        max_units_per_day=payload.max_units_per_day, calendar_id=payload.calendar_id,
        notes=payload.notes, is_active=payload.is_active,
    )
    db.add(row)
    db.flush()
    audit_record(db, ctx, request, "planning.resource_created", "resource", row.id, {"code": row.code, "name": row.name})
    db.commit()
    return controls.serialize_resource(row)


@router.patch("/resources/{resource_id}")
def update_resource(
    resource_id: str,
    payload: ResourceUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    row = _resource_or_404(db, ctx, resource_id)
    data = payload.model_dump(exclude_unset=True)
    if "code" in data and data["code"]:
        dup = db.scalars(
            select(PlanResource).where(
                PlanResource.project_id == row.project_id,
                PlanResource.code == data["code"],
                PlanResource.id != row.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="A resource with that code already exists in this project")
    if data.get("calendar_id"):
        cal = calendar_or_404_ctx(db, ctx, data["calendar_id"])
        if cal.project_id != row.project_id:
            raise HTTPException(status_code=400, detail="Calendar must belong to this project")
    for key, value in data.items():
        if key == "calendar_id" or value is not None:
            setattr(row, key, value)
    audit_record(db, ctx, request, "planning.resource_updated", "resource", row.id, data)
    db.commit()
    return controls.serialize_resource(row)


@router.delete("/resources/{resource_id}", status_code=204)
def delete_resource(
    resource_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    row = _resource_or_404(db, ctx, resource_id)
    assignments = db.scalars(
        select(PlanResourceAssignment).where(PlanResourceAssignment.resource_id == row.id)
    ).all()
    for asg in assignments:
        db.delete(asg)
    # Flush child deletes before the parent so the ORM does not rely on the
    # database-level ON DELETE CASCADE (which would make the child DELETE
    # statements match zero rows).
    db.flush()
    audit_record(db, ctx, request, "planning.resource_deleted", "resource", row.id, {"name": row.name})
    db.delete(row)
    db.commit()
    return None


def _assignment_payload(db: Session, project_id: str, assignments=None) -> list:
    if assignments is None:
        assignments = db.scalars(
            select(PlanResourceAssignment)
            .where(PlanResourceAssignment.project_id == project_id)
            .order_by(PlanResourceAssignment.created_at.asc())
        ).all()
    acts = {
        a.id: a
        for a in db.scalars(select(PlanActivity).where(PlanActivity.project_id == project_id)).all()
    }
    resources = {
        r.id: r
        for r in db.scalars(select(PlanResource).where(PlanResource.project_id == project_id)).all()
    }
    return [
        controls.serialize_assignment(a, acts.get(a.activity_id), resources.get(a.resource_id))
        for a in assignments
    ]


@router.get("/projects/{project_id}/assignments")
def list_assignments(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    items = _assignment_payload(db, project_id)
    return {"items": items, "total": len(items)}


@router.post("/projects/{project_id}/assignments", status_code=201)
def create_assignment(
    project_id: str,
    payload: AssignmentIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    act = activity_or_404_ctx(db, ctx, payload.activity_id)
    if act.project_id != project_id:
        raise HTTPException(status_code=400, detail="Activity must belong to this project")
    resource = _resource_or_404(db, ctx, payload.resource_id)
    if resource.project_id != project_id:
        raise HTTPException(status_code=400, detail="Resource must belong to this project")
    if db.scalars(
        select(PlanResourceAssignment).where(
            PlanResourceAssignment.activity_id == act.id,
            PlanResourceAssignment.resource_id == resource.id,
        )
    ).first():
        raise HTTPException(status_code=409, detail="This resource is already assigned to the activity")
    row = PlanResourceAssignment(
        company_id=ctx.company.id, project_id=project_id, activity_id=act.id,
        resource_id=resource.id, units_per_day=payload.units_per_day, notes=payload.notes,
    )
    db.add(row)
    db.flush()
    audit_record(db, ctx, request, "planning.assignment_created", "assignment", row.id, {
        "activity": act.code, "resource": resource.code, "units_per_day": row.units_per_day,
    })
    db.commit()
    return _assignment_payload(db, project_id, [row])[0]


@router.patch("/assignments/{assignment_id}")
def update_assignment(
    assignment_id: str,
    payload: AssignmentUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanResourceAssignment, assignment_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Resource assignment not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(row, key, value)
    db.flush()
    audit_record(db, ctx, request, "planning.assignment_updated", "assignment", row.id)
    db.commit()
    return _assignment_payload(db, row.project_id, [row])[0]


@router.delete("/assignments/{assignment_id}", status_code=204)
def delete_assignment(
    assignment_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanResourceAssignment, assignment_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Resource assignment not found")
    audit_record(db, ctx, request, "planning.assignment_deleted", "assignment", row.id)
    db.delete(row)
    db.commit()
    return None


@router.get("/projects/{project_id}/resources/histogram")
def get_histogram(
    project_id: str,
    granularity: str = Query(default="day", pattern="^(day|week|month)$"),
    start: Optional[date] = None,
    end: Optional[date] = None,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    return controls.resource_histogram(db, ctx.company.id, project, granularity=granularity, start=start, end=end)


@router.post("/projects/{project_id}/levelling/preview")
def levelling_preview_endpoint(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    return controls.levelling_preview(db, ctx.company.id, project)


@router.post("/projects/{project_id}/levelling/apply")
def levelling_apply_endpoint(
    project_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.resources")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    preview = controls.levelling_preview(db, ctx.company.id, project)
    applied = 0
    for adj in preview.get("adjustments", []):
        act = db.get(PlanActivity, adj["activity_id"])
        if act is None or act.company_id != ctx.company.id or act.project_id != project_id:
            continue
        if act.status != "not_started":
            continue
        to_start = adj.get("to_start")
        if to_start is None:
            continue
        if isinstance(to_start, str):
            to_start = date.fromisoformat(to_start[:10])
        act.constraint_type = "SNET"
        act.constraint_date = to_start
        applied += 1
    db.flush()
    result, settings, run = reschedule(
        db, ctx, project_id, "levelling_applied", request,
        "planning.levelling_applied", "project", project_id,
        {"applied_adjustments": applied},
    )
    return {
        "applied_count": applied,
        "adjustments": preview.get("adjustments", []),
        "before": preview.get("before"),
        "project_finish": result.project_finish,
        "critical_count": result.critical_count,
        "run": serialize_run(run, ctx.user.full_name) if run else None,
    }


# =========================================================================== #
# Cost loading, EVM, cash flow
# =========================================================================== #
def _budget_item_for_project(db: Session, ctx, project_id: str, item_id: Optional[str]):
    if not item_id:
        return None
    row = db.execute(
        select(BudgetItem, Budget)
        .join(Budget, Budget.id == BudgetItem.budget_id)
        .where(BudgetItem.id == item_id, Budget.company_id == ctx.company.id)
    ).first()
    if row is None:
        raise HTTPException(status_code=400, detail="BOQ / budget item not found")
    item, budget = row
    if budget.project_id != project_id:
        raise HTTPException(status_code=400, detail="BOQ / budget item belongs to another project")
    return item


def _sync_activity_cost(db: Session, activity_id: str) -> None:
    act = db.get(PlanActivity, activity_id)
    if act is None:
        return
    total = db.scalar(
        select(func.coalesce(func.sum(PlanCostAllocation.amount), 0)).where(
            PlanCostAllocation.activity_id == activity_id
        )
    )
    act.budgeted_cost = Decimal(str(total or 0))


@router.get("/projects/{project_id}/cost-loading")
def get_cost_loading(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    return controls.cost_loading(db, ctx.company.id, project)


@router.post("/projects/{project_id}/cost-allocations", status_code=201)
def create_cost_allocation(
    project_id: str,
    payload: CostAllocationIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.cost")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    act = activity_or_404_ctx(db, ctx, payload.activity_id)
    if act.project_id != project_id:
        raise HTTPException(status_code=400, detail="Activity must belong to this project")
    _budget_item_for_project(db, ctx, project_id, payload.budget_item_id)
    row = PlanCostAllocation(
        company_id=ctx.company.id, project_id=project_id, activity_id=act.id,
        budget_item_id=payload.budget_item_id, cost_type=payload.cost_type,
        description=payload.description, amount=payload.amount,
    )
    db.add(row)
    db.flush()
    _sync_activity_cost(db, act.id)
    db.flush()
    audit_record(db, ctx, request, "planning.cost_allocation_created", "cost_allocation", row.id, {
        "activity": act.code, "amount": payload.amount, "budget_item_id": payload.budget_item_id,
    })
    db.commit()
    return next(a for a in controls.cost_loading(db, ctx.company.id, project_or_404_ctx(db, ctx, project_id))["allocations"] if a["id"] == row.id)


@router.patch("/cost-allocations/{allocation_id}")
def update_cost_allocation(
    allocation_id: str,
    payload: CostAllocationUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.cost")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanCostAllocation, allocation_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Cost allocation not found")
    data = payload.model_dump(exclude_unset=True)
    if "budget_item_id" in data:
        _budget_item_for_project(db, ctx, row.project_id, data["budget_item_id"])
    for key, value in data.items():
        if key == "budget_item_id" or value is not None:
            setattr(row, key, value)
    db.flush()
    _sync_activity_cost(db, row.activity_id)
    audit_record(db, ctx, request, "planning.cost_allocation_updated", "cost_allocation", row.id, data)
    db.commit()
    project = project_or_404_ctx(db, ctx, row.project_id)
    return next(a for a in controls.cost_loading(db, ctx.company.id, project)["allocations"] if a["id"] == row.id)


@router.delete("/cost-allocations/{allocation_id}", status_code=204)
def delete_cost_allocation(
    allocation_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.cost")),
    db: Session = Depends(get_db),
):
    row = db.get(PlanCostAllocation, allocation_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Cost allocation not found")
    activity_id = row.activity_id
    audit_record(db, ctx, request, "planning.cost_allocation_deleted", "cost_allocation", row.id)
    db.delete(row)
    db.flush()
    _sync_activity_cost(db, activity_id)
    db.commit()
    return None


@router.get("/projects/{project_id}/evm")
def get_evm(
    project_id: str,
    as_of: Optional[date] = None,
    series: bool = Query(default=True),
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    data = controls.evm_data(db, ctx.company.id, project, as_of=as_of, include_series=series)
    snapshots = db.scalars(
        select(PlanEvmSnapshot)
        .where(PlanEvmSnapshot.project_id == project_id)
        .order_by(PlanEvmSnapshot.snapshot_date.desc(), PlanEvmSnapshot.created_at.desc())
        .limit(12)
    ).all()
    data["snapshots"] = [controls.serialize_evm_snapshot(s) for s in snapshots]
    return data


@router.post("/projects/{project_id}/evm/snapshots", status_code=201)
def create_evm_snapshot(
    project_id: str,
    payload: EvmSnapshotIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.cost")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    data = controls.evm_data(db, ctx.company.id, project, as_of=payload.as_of, include_series=False)
    snap = PlanEvmSnapshot(
        company_id=ctx.company.id,
        project_id=project_id,
        snapshot_date=date.today(),
        data_date=data["data_date"],
        bac=data["bac"], pv=data["pv"], ev=data["ev"], ac=data["ac"],
        sv=data["sv"], cv=data["cv"], spi=data["spi"], cpi=data["cpi"],
        eac=data["eac"], etc=data["etc"], vac=data["vac"], tcpi=data["tcpi"],
        notes=payload.notes, created_by=ctx.user.id,
    )
    db.add(snap)
    db.flush()
    audit_record(db, ctx, request, "planning.evm_snapshot_created", "evm_snapshot", snap.id, {
        "data_date": str(data["data_date"]), "spi": data["spi"], "cpi": data["cpi"],
    })
    db.commit()
    return controls.serialize_evm_snapshot(snap)


@router.get("/projects/{project_id}/evm/snapshots")
def list_evm_snapshots(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    rows = db.scalars(
        select(PlanEvmSnapshot)
        .where(PlanEvmSnapshot.project_id == project_id)
        .order_by(PlanEvmSnapshot.snapshot_date.desc(), PlanEvmSnapshot.created_at.desc())
    ).all()
    return {"items": [controls.serialize_evm_snapshot(r) for r in rows], "total": len(rows)}


@router.get("/projects/{project_id}/cash-flow")
def get_cash_flow(
    project_id: str,
    as_of: Optional[date] = None,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    data = controls.evm_data(db, ctx.company.id, project, as_of=as_of, include_series=True)
    return {
        "project_id": project_id,
        "data_date": data["data_date"],
        "currency": data["currency"],
        "series": data.get("series", []),
        "cash_flow": data.get("cash_flow", []),
        "bac": data["bac"],
        "eac": data["eac"],
    }
