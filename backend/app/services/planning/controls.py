from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import (
    Budget,
    BudgetItem,
    Commitment,
    Expense,
    LPO,
    LPOItem,
    PlanActivity,
    PlanBaseline,
    PlanBaselineActivity,
    PlanBaselineRelationship,
    PlanCostAllocation,
    PlanEvmSnapshot,
    PlanProgressEntry,
    PlanProgressUpdate,
    PlanProjectSettings,
    PlanRelationship,
    PlanResource,
    PlanResourceAssignment,
    PlanWbsNode,
    Project,
    utcnow,
)
from ..scheduling import (
    ActivityInput,
    CalendarSpec,
    RelationshipInput,
    ScheduleOptions,
    SchedulingError,
    run_cpm,
)
from .core import (
    build_schedule_inputs,
    calendar_specs,
    ensure_setup,
    run_engine_for_project,
    schedule_project,
)

ZERO = Decimal("0.00")


def q(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# =========================================================================== #
# Baselines
# =========================================================================== #
def serialize_baseline(row: PlanBaseline, activity_count: int = 0) -> dict:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "description": row.description,
        "status": row.status,
        "is_primary": bool(row.is_primary),
        "data_date": row.data_date,
        "project_start": row.project_start,
        "project_finish": row.project_finish,
        "total_budget": float(row.total_budget or 0),
        "activity_count": activity_count,
        "approved_by": row.approved_by,
        "approved_at": row.approved_at,
        "rejection_reason": row.rejection_reason,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def primary_baseline(db: Session, company_id: str, project_id: str) -> Optional[PlanBaseline]:
    return db.scalars(
        select(PlanBaseline)
        .where(
            PlanBaseline.company_id == company_id,
            PlanBaseline.project_id == project_id,
            PlanBaseline.status == "approved",
        )
        .order_by(PlanBaseline.is_primary.desc(), PlanBaseline.approved_at.desc())
    ).first()


def create_baseline(
    db: Session,
    company_id: str,
    project_id: str,
    name: str,
    description: str,
    user_id: Optional[str],
) -> PlanBaseline:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise SchedulingError("Project not found")
    if db.scalars(
        select(PlanBaseline).where(
            PlanBaseline.project_id == project_id, PlanBaseline.name == name
        )
    ).first():
        raise SchedulingError(f"A baseline named '{name}' already exists for this project")
    result, settings, _ = schedule_project(
        db, company_id, project_id, trigger="baseline", user_id=user_id, create_run=False
    )
    wbs_map = {
        node.id: node
        for node in db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project_id)).all()
    }
    activities = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == company_id, PlanActivity.project_id == project_id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    total_budget = sum((q(act.budgeted_cost) for act in activities), ZERO)
    baseline = PlanBaseline(
        company_id=company_id,
        project_id=project_id,
        name=name,
        description=description,
        status="draft",
        data_date=settings.data_date,
        project_start=result.project_start,
        project_finish=result.project_finish,
        total_budget=total_budget,
        created_by=user_id,
    )
    db.add(baseline)
    db.flush()
    for idx, act in enumerate(activities):
        wbs = wbs_map.get(act.wbs_id or "")
        res = result.activities.get(act.id, {})
        db.add(
            PlanBaselineActivity(
                company_id=company_id,
                baseline_id=baseline.id,
                source_activity_id=act.id,
                code=act.code,
                name=act.name,
                wbs_code=wbs.code if wbs else "",
                wbs_name=wbs.name if wbs else "",
                duration_days=act.duration_days,
                start_date=res.get("early_start", act.early_start),
                finish_date=res.get("early_finish", act.early_finish),
                total_float=res.get("total_float"),
                is_critical=bool(res.get("is_critical")),
                budgeted_cost=q(act.budgeted_cost),
                percent_complete=float(act.percent_complete or 0),
                sort_order=act.sort_order if act.sort_order is not None else idx,
            )
        )
    relationships = db.scalars(
        select(PlanRelationship).where(
            PlanRelationship.company_id == company_id, PlanRelationship.project_id == project_id
        )
    ).all()
    for rel in relationships:
        db.add(
            PlanBaselineRelationship(
                company_id=company_id,
                baseline_id=baseline.id,
                predecessor_id=rel.predecessor_id,
                successor_id=rel.successor_id,
                rel_type=rel.rel_type,
                lag_days=rel.lag_days,
            )
        )
    db.flush()
    return baseline


def snapshot_baseline(db: Session, baseline: PlanBaseline) -> List[PlanBaselineActivity]:
    return db.scalars(
        select(PlanBaselineActivity)
        .where(PlanBaselineActivity.baseline_id == baseline.id)
        .order_by(PlanBaselineActivity.sort_order.asc(), PlanBaselineActivity.code.asc())
    ).all()


def compare_baseline(db: Session, company_id: str, project: Project, baseline: PlanBaseline) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    specs = calendar_specs(db, company_id, project.id)
    default_cal = specs.get(settings.default_calendar_id or "") or next(iter(specs.values()), None)
    current_acts = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == company_id, PlanActivity.project_id == project.id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    wbs_map = {
        node.id: node
        for node in db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project.id)).all()
    }
    base_rows = snapshot_baseline(db, baseline)
    current_map = {act.id: act for act in current_acts}
    # A programme replaced by an XER/MSPDI import gets fresh activity IDs. Fall
    # back to activity codes for those rows so baseline comparison still works.
    current_by_code: Dict[str, PlanActivity] = {}
    for act in current_acts:
        current_by_code.setdefault(act.code, act)
    matched_ids = set()

    def wdiff(a: Optional[date], b: Optional[date]) -> Optional[int]:
        if a is None or b is None:
            return None
        if default_cal is None:
            return (b - a).days
        return default_cal.diff_workdays(a, b)

    rows = []
    for base in base_rows:
        act = current_map.get(base.source_activity_id) or current_by_code.get(base.code)
        if act is not None:
            matched_ids.add(act.id)
        if act is None:
            rows.append(
                {
                    "source_activity_id": base.source_activity_id,
                    "code": base.code,
                    "name": base.name,
                    "wbs_code": base.wbs_code,
                    "status": "removed",
                    "baseline_start": base.start_date,
                    "baseline_finish": base.finish_date,
                    "current_start": None,
                    "current_finish": None,
                    "start_variance_days": None,
                    "finish_variance_days": None,
                    "duration_variance_days": None,
                    "float_variance_days": None,
                    "cost_variance": None,
                    "baseline_duration": base.duration_days,
                    "current_duration": None,
                    "baseline_cost": float(base.budgeted_cost or 0),
                    "current_cost": None,
                    "baseline_critical": bool(base.is_critical),
                    "current_critical": False,
                    "percent_complete": 0,
                }
            )
            continue
        start_var = wdiff(base.start_date, act.early_start)
        finish_var = wdiff(base.finish_date, act.early_finish)
        dur_var = act.duration_days - base.duration_days
        float_var = (
            int(act.total_float or 0) - int(base.total_float)
            if base.total_float is not None and act.total_float is not None
            else None
        )
        cost_var = float(q(act.budgeted_cost) - q(base.budgeted_cost))
        changed = any(
            value not in (None, 0)
            for value in (start_var, finish_var, dur_var, float_var)
        ) or abs(cost_var) > 0.005 or bool(base.is_critical) != bool(act.is_critical)
        rows.append(
            {
                "source_activity_id": act.id,
                "code": act.code,
                "name": act.name,
                "wbs_code": wbs_map[act.wbs_id].code if act.wbs_id in wbs_map else base.wbs_code,
                "status": "changed" if changed else "unchanged",
                "baseline_start": base.start_date,
                "baseline_finish": base.finish_date,
                "current_start": act.early_start,
                "current_finish": act.early_finish,
                "start_variance_days": start_var,
                "finish_variance_days": finish_var,
                "duration_variance_days": dur_var,
                "float_variance_days": float_var,
                "cost_variance": cost_var,
                "baseline_duration": base.duration_days,
                "current_duration": act.duration_days,
                "baseline_cost": float(base.budgeted_cost or 0),
                "current_cost": float(act.budgeted_cost or 0),
                "baseline_critical": bool(base.is_critical),
                "current_critical": bool(act.is_critical),
                "percent_complete": float(act.percent_complete or 0),
            }
        )
    for act in current_acts:
        if act.id in matched_ids:
            continue
        wbs = wbs_map.get(act.wbs_id or "")
        rows.append(
            {
                "source_activity_id": act.id,
                "code": act.code,
                "name": act.name,
                "wbs_code": wbs.code if wbs else "",
                "status": "new",
                "baseline_start": None,
                "baseline_finish": None,
                "current_start": act.early_start,
                "current_finish": act.early_finish,
                "start_variance_days": None,
                "finish_variance_days": None,
                "duration_variance_days": act.duration_days,
                "float_variance_days": None,
                "cost_variance": float(q(act.budgeted_cost)),
                "baseline_duration": 0,
                "current_duration": act.duration_days,
                "baseline_cost": 0.0,
                "current_cost": float(act.budgeted_cost or 0),
                "baseline_critical": False,
                "current_critical": bool(act.is_critical),
                "percent_complete": float(act.percent_complete or 0),
            }
        )
    current_finish = max((act.early_finish for act in current_acts if act.early_finish), default=None)
    current_start = min((act.early_start for act in current_acts if act.early_start), default=None)
    critical_now = {act.id for act in current_acts if act.is_critical}
    critical_base = set()
    for base in base_rows:
        if not base.is_critical:
            continue
        matched = current_map.get(base.source_activity_id) or current_by_code.get(base.code)
        if matched is not None:
            critical_base.add(matched.id)
    summary = {
        "baseline_id": baseline.id,
        "baseline_name": baseline.name,
        "baseline_project_start": baseline.project_start,
        "baseline_project_finish": baseline.project_finish,
        "current_project_start": current_start,
        "current_project_finish": current_finish,
        "project_start_variance_days": wdiff(baseline.project_start, current_start),
        "project_finish_variance_days": wdiff(baseline.project_finish, current_finish),
        "added_count": sum(1 for row in rows if row["status"] == "new"),
        "removed_count": sum(1 for row in rows if row["status"] == "removed"),
        "changed_count": sum(1 for row in rows if row["status"] == "changed"),
        "unchanged_count": sum(1 for row in rows if row["status"] == "unchanged"),
        "critical_added": sorted(critical_now - critical_base),
        "critical_removed": sorted(critical_base - critical_now),
        "total_budget_variance": float(
            sum((q(act.budgeted_cost) for act in current_acts), ZERO) - q(baseline.total_budget)
        ),
    }
    return {"baseline": serialize_baseline(baseline, len(base_rows)), "summary": summary, "rows": rows}


# =========================================================================== #
# Progress updates
# =========================================================================== #
def serialize_progress_update(
    db: Session, update: PlanProgressUpdate, include_entries: bool = True
) -> dict:
    entries = db.scalars(
        select(PlanProgressEntry).where(PlanProgressEntry.update_id == update.id)
    ).all()
    data = {
        "id": update.id,
        "project_id": update.project_id,
        "period_type": update.period_type,
        "period_date": update.period_date,
        "title": update.title,
        "notes": update.notes,
        "status": update.status,
        "submitted_by": update.submitted_by,
        "submitted_at": update.submitted_at,
        "reviewed_by": update.reviewed_by,
        "reviewed_at": update.reviewed_at,
        "review_comment": update.review_comment,
        "entry_count": len(entries),
        "created_by": update.created_by,
        "created_at": update.created_at,
        "updated_at": update.updated_at,
    }
    if include_entries:
        data["entries"] = [
            {
                "id": row.id,
                "activity_id": row.activity_id,
                "percent_complete": row.percent_complete,
                "actual_start": row.actual_start,
                "actual_finish": row.actual_finish,
                "remaining_duration": row.remaining_duration,
                "notes": row.notes,
            }
            for row in entries
        ]
    return data


def apply_progress_update(db: Session, update: PlanProgressUpdate) -> None:
    entries = db.scalars(
        select(PlanProgressEntry).where(PlanProgressEntry.update_id == update.id)
    ).all()
    for entry in entries:
        act = db.get(PlanActivity, entry.activity_id)
        if act is None:
            continue
        pct = max(0.0, min(100.0, float(entry.percent_complete or 0)))
        act.percent_complete = pct
        if pct >= 100:
            act.status = "completed"
            act.actual_start = entry.actual_start or act.actual_start or entry.actual_finish or update.period_date
            act.actual_finish = entry.actual_finish or update.period_date
            act.remaining_duration = 0
        elif pct > 0:
            act.status = "in_progress"
            act.actual_start = entry.actual_start or act.actual_start or update.period_date
            act.actual_finish = None
            if entry.remaining_duration is not None:
                act.remaining_duration = max(1, int(entry.remaining_duration))
            elif act.activity_type == "milestone":
                act.remaining_duration = 0
            else:
                act.remaining_duration = max(
                    1, int(round(act.duration_days * (1.0 - pct / 100.0)))
                )
        else:
            act.status = "not_started"
            act.actual_start = None
            act.actual_finish = None
            act.remaining_duration = act.duration_days
    settings, _ = ensure_setup(db, update.company_id, db.get(Project, update.project_id))
    if settings.data_date is None or update.period_date > settings.data_date:
        settings.data_date = update.period_date
    update.status = "approved"
    update.reviewed_at = utcnow()
    project = db.get(Project, update.project_id)
    if project is not None:
        acts = db.scalars(
            select(PlanActivity).where(
                PlanActivity.company_id == update.company_id,
                PlanActivity.project_id == update.project_id,
            )
        ).all()
        weights = [max(float(a.budgeted_cost or 0), float(a.duration_days or 0), 1.0) for a in acts]
        if acts:
            project.progress = round(
                sum(float(a.percent_complete or 0) * w for a, w in zip(acts, weights))
                / sum(weights),
                1,
            )


def lookahead(db: Session, company_id: str, project_id: str, weeks: int = 2) -> dict:
    st = db.scalars(
        select(PlanProjectSettings).where(PlanProjectSettings.project_id == project_id)
    ).first()
    start = (st.data_date if st and st.data_date else date.today())
    end = start + timedelta(days=7 * weeks)
    acts = db.scalars(
        select(PlanActivity)
        .where(
            PlanActivity.company_id == company_id,
            PlanActivity.project_id == project_id,
            PlanActivity.status != "completed",
        )
        .order_by(PlanActivity.early_start.asc())
    ).all()
    assignments = db.scalars(
        select(PlanResourceAssignment).where(PlanResourceAssignment.project_id == project_id)
    ).all()
    res_map = {
        r.id: r
        for r in db.scalars(select(PlanResource).where(PlanResource.project_id == project_id)).all()
    }
    assign_by_act: Dict[str, List[dict]] = {}
    for a in assignments:
        r = res_map.get(a.resource_id)
        assign_by_act.setdefault(a.activity_id, []).append(
            {
                "resource_name": r.name if r else "",
                "resource_type": r.resource_type if r else "",
                "units_per_day": a.units_per_day,
                "unit": r.unit if r else "",
            }
        )
    rows = []
    for act in acts:
        if act.early_start and act.early_finish and act.early_start <= end and act.early_finish >= start:
            rows.append(
                {
                    "activity_id": act.id,
                    "code": act.code,
                    "name": act.name,
                    "status": act.status,
                    "percent_complete": float(act.percent_complete or 0),
                    "early_start": act.early_start,
                    "early_finish": act.early_finish,
                    "duration_days": act.duration_days,
                    "remaining_duration": act.remaining_duration,
                    "total_float": act.total_float,
                    "is_critical": bool(act.is_critical),
                    "resources": assign_by_act.get(act.id, []),
                }
            )
    return {"from_date": start, "to_date": end, "weeks": weeks, "rows": rows}


# =========================================================================== #
# Resources, histogram and levelling
# =========================================================================== #
def serialize_resource(row: PlanResource, assignment_count: int = 0) -> dict:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "code": row.code,
        "name": row.name,
        "resource_type": row.resource_type,
        "unit": row.unit,
        "standard_rate": float(row.standard_rate or 0),
        "max_units_per_day": row.max_units_per_day,
        "calendar_id": row.calendar_id,
        "notes": row.notes,
        "is_active": bool(row.is_active),
        "assignment_count": assignment_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_assignment(
    row: PlanResourceAssignment, act: Optional[PlanActivity], res: Optional[PlanResource]
) -> dict:
    dur = max(int(act.duration_days or 0), 1) if act and act.activity_type != "milestone" else 0
    total_units = float(row.units_per_day or 0) * dur
    planned_cost = total_units * float(res.standard_rate or 0) if res else 0.0
    return {
        "id": row.id,
        "project_id": row.project_id,
        "activity_id": row.activity_id,
        "activity_code": act.code if act else "",
        "activity_name": act.name if act else "",
        "activity_start": act.early_start if act else None,
        "activity_finish": act.early_finish if act else None,
        "activity_status": act.status if act else "",
        "resource_id": row.resource_id,
        "resource_code": res.code if res else "",
        "resource_name": res.name if res else "",
        "resource_type": res.resource_type if res else "",
        "unit": res.unit if res else "",
        "standard_rate": float(res.standard_rate or 0) if res else 0.0,
        "units_per_day": row.units_per_day,
        "total_units": total_units,
        "planned_cost": round(planned_cost, 2),
        "notes": row.notes,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _daily_demand(
    result_activities: Dict[str, dict],
    assignments: List[PlanResourceAssignment],
    resources: Dict[str, PlanResource],
    calendars: Dict[str, CalendarSpec],
    default_cal: Optional[CalendarSpec],
    start: date,
    end: date,
) -> Dict[Tuple[date, str], float]:
    demand: Dict[Tuple[date, str], float] = {}
    for asg in assignments:
        res_act = result_activities.get(asg.activity_id)
        if not res_act or res_act.get("status") == "completed":
            continue
        s = res_act.get("early_start")
        f = res_act.get("early_finish")
        if not s or not f:
            continue
        if f < start or s > end:
            continue
        cal = calendars.get(res_act.get("calendar_id") or "") or default_cal
        if cal is None:
            days = [s + timedelta(days=i) for i in range((f - s).days + 1)]
        else:
            days = cal.working_days_between_dates(max(s, start), min(f, end))
        if not days and res_act.get("duration_days", 0) == 0:
            if start <= s <= end:
                days = [s]
        units = float(asg.units_per_day or 0)
        for day in days:
            key = (day, asg.resource_id)
            demand[key] = demand.get(key, 0.0) + units
    return demand


def resource_histogram(
    db: Session,
    company_id: str,
    project: Project,
    granularity: str = "day",
    start: Optional[date] = None,
    end: Optional[date] = None,
) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    calendars = calendar_specs(db, company_id, project.id)
    default_cal = calendars.get(settings.default_calendar_id or "")
    acts = db.scalars(
        select(PlanActivity).where(
            PlanActivity.company_id == company_id, PlanActivity.project_id == project.id
        )
    ).all()
    resources = db.scalars(
        select(PlanResource)
        .where(PlanResource.company_id == company_id, PlanResource.project_id == project.id)
        .order_by(PlanResource.resource_type.asc(), PlanResource.name.asc())
    ).all()
    res_map = {r.id: r for r in resources}
    assignments = db.scalars(
        select(PlanResourceAssignment).where(PlanResourceAssignment.project_id == project.id)
    ).all()
    result_acts = {
        a.id: {
            "early_start": a.early_start,
            "early_finish": a.early_finish,
            "status": a.status,
            "calendar_id": a.calendar_id,
            "duration_days": a.duration_days,
        }
        for a in acts
    }
    starts = [a.early_start for a in acts if a.early_start]
    finishes = [a.early_finish for a in acts if a.early_finish]
    if start is None:
        start = settings.data_date or (min(starts) if starts else date.today())
    if end is None:
        end = max(finishes) if finishes else start + timedelta(days=30)
        if end < start:
            end = start + timedelta(days=30)
    demand = _daily_demand(result_acts, assignments, res_map, calendars, default_cal, start, end)

    def period_key(day: date) -> date:
        if granularity == "week":
            return day - timedelta(days=day.weekday())
        if granularity == "month":
            return date(day.year, day.month, 1)
        return day

    periods: Dict[date, Dict[str, float]] = {}
    for (day, rid), qty in demand.items():
        if day < start or day > end:
            continue
        key = period_key(day)
        periods.setdefault(key, {})
        periods[key][rid] = periods[key].get(rid, 0.0) + qty
    # For week/month granularity average daily demand across working days in period.
    factor: Dict[date, float] = {}
    for key in periods:
        if granularity == "day":
            factor[key] = 1.0
        elif granularity == "week":
            factor[key] = 5.0
        else:
            import calendar as _calendar

            factor[key] = float(
                sum(
                    1
                    for d in range(1, _calendar.monthrange(key.year, key.month)[1] + 1)
                    if date(key.year, key.month, d).weekday() < 5
                )
            ) or 1.0
    rows = []
    overallocated = []
    totals_by_type: Dict[str, List[float]] = {}
    for key in sorted(periods):
        values = periods[key]
        row = {
            "period": key,
            "label": key.isoformat(),
            "demand": {},
            "overallocated": [],
        }
        for rid, qty in values.items():
            res = res_map.get(rid)
            if not res:
                continue
            avg = qty / factor[key] if granularity != "day" else qty
            cap = float(res.max_units_per_day or 0) * factor[key]
            row["demand"][rid] = round(avg, 2)
            if qty > cap + 1e-6:
                row["overallocated"].append(rid)
                overallocated.append(
                    {
                        "resource_id": rid,
                        "resource_code": res.code,
                        "resource_name": res.name,
                        "resource_type": res.resource_type,
                        "period": key,
                        "demand": round(qty, 2),
                        "available": round(cap, 2),
                        "over_by": round(qty - cap, 2),
                    }
                )
            t = res.resource_type
            totals_by_type.setdefault(t, [])
            totals_by_type[t].append(avg)
        row["totals"] = {
            t: round(sum(row["demand"].get(r.id, 0.0) for r in resources if r.resource_type == t), 2)
            for t in {r.resource_type for r in resources}
        }
        rows.append(row)
    summary = {
        "resource_count": len(resources),
        "assignment_count": len(assignments),
        "period_count": len(rows),
        "overallocation_count": len(overallocated),
        "overallocated_resources": sorted({o["resource_id"] for o in overallocated}),
        "from_date": start,
        "to_date": end,
        "granularity": granularity,
    }
    return {
        "resources": [serialize_resource(r) for r in resources],
        "periods": rows,
        "overallocations": overallocated,
        "summary": summary,
    }


def levelling_preview(
    db: Session, company_id: str, project: Project, max_iterations: int = 200
) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    act_inputs, rel_inputs, calendars, _ = build_schedule_inputs(db, company_id, project.id)
    default_cal_id = settings.default_calendar_id
    default_cal = calendars.get(default_cal_id or "") or next(iter(calendars.values()), None)
    options = ScheduleOptions(
        schedule_start=settings.schedule_start or date.today(),
        data_date=settings.data_date,
        must_finish_date=settings.must_finish_date,
        critical_float_threshold=settings.critical_float_threshold,
        near_critical_days=settings.near_critical_days,
    )
    activities_by_id = {a.id: a for a in act_inputs}
    resources = {
        r.id: r
        for r in db.scalars(select(PlanResource).where(PlanResource.project_id == project.id)).all()
    }
    asg_rows = db.scalars(
        select(PlanResourceAssignment).where(PlanResourceAssignment.project_id == project.id)
    ).all()
    relevant = [a for a in asg_rows if a.resource_id in resources]
    if not relevant:
        result = run_cpm(act_inputs, rel_inputs, calendars, options, default_cal_id)
        return {
            "adjustments": [],
            "iterations": 0,
            "before": _levelling_summary(result, {}),
            "after": _levelling_summary(result, {}),
            "activities": [],
            "message": "No resource assignments to level",
        }

    original = run_cpm(act_inputs, rel_inputs, calendars, options, default_cal_id)
    # Stable priority order taken from the original schedule: activities with
    # more total float yield first, ties broken by latest start then stable id.
    # Keeping this fixed prevents two activities chasing each other day by day.
    priority = {
        aid: (
            -int(row.get("total_float") or 0),
            -row["early_start"].toordinal(),
            aid,
        )
        for aid, row in original.activities.items()
    }
    work_inputs = [
        ActivityInput(**{**a.__dict__}) for a in act_inputs
    ]
    work_map = {a.id: a for a in work_inputs}
    adjustments: Dict[str, dict] = {}
    iterations = 0
    result = original
    before_summary = _levelling_summary(
        original, _count_overload(original, relevant, resources, calendars, default_cal)
    )
    for _ in range(max_iterations):
        overload = _find_overload(result, relevant, resources, calendars, default_cal, set(adjustments))
        if overload is None:
            break
        day, rid, contributors = overload
        candidates = [aid for aid in contributors if work_map[aid].status == "not_started"]
        if not candidates:
            # No movable activity on this overloaded day; skip this pair by
            # remembering it so the loop can find another overload.
            break
        chosen = sorted(candidates, key=lambda aid: priority.get(aid, (0, 0, aid)))[0]
        act = work_map[chosen]
        act_cal = calendars.get(act.calendar_id or "") or default_cal
        old_start = result.activities[chosen]["early_start"]
        if act.constraint_type == "SNET" and act.constraint_date:
            new_date = act_cal.add_workdays(act.constraint_date, 1)
        else:
            new_date = act_cal.add_workdays(old_start, 1)
        act.constraint_type = "SNET"
        act.constraint_date = new_date
        iterations += 1
        previous_start = result.activities[chosen]["early_start"]
        result = run_cpm(work_inputs, rel_inputs, calendars, options, default_cal_id)
        new_start = result.activities[chosen]["early_start"]
        if chosen not in adjustments:
            adjustments[chosen] = {
                "activity_id": chosen,
                "code": act.code,
                "name": act.name,
                "from_start": previous_start,
                "to_start": new_start,
                "original_start": original.activities[chosen]["early_start"],
                "original_finish": original.activities[chosen]["early_finish"],
                "new_finish": None,
                "delay_days": 0,
                "resource_name": resources[rid].name if rid in resources else "",
            }
        adjustments[chosen]["to_start"] = new_start
        adjustments[chosen]["new_finish"] = result.activities[chosen]["early_finish"]
        adjustments[chosen]["delay_days"] = act_cal.diff_workdays(
            original.activities[chosen]["early_start"], new_start
        )
        if new_start == previous_start and act.constraint_date == new_date:
            # Safety: constraint movement had no effect (should not normally
            # happen for a not-started activity), avoid an infinite loop.
            break

    final_overload = _count_overload(result, relevant, resources, calendars, default_cal)
    after_summary = _levelling_summary(result, final_overload)
    return {
        "adjustments": list(adjustments.values()),
        "iterations": iterations,
        "before": before_summary,
        "after": after_summary,
        "activities": [
            {
                "activity_id": a.id,
                "early_start": result.activities[a.id]["early_start"],
                "early_finish": result.activities[a.id]["early_finish"],
                "total_float": result.activities[a.id]["total_float"],
            }
            for a in work_inputs
        ],
        "message": (
            "Resource plan levelled within the iteration limit; review residual overallocations."
            if final_overload and iterations >= max_iterations
            else "Levelling preview complete."
        ),
    }


def _count_overload(
    result,
    assignments: List[PlanResourceAssignment],
    resources: Dict[str, PlanResource],
    calendars: Dict[str, CalendarSpec],
    default_cal: Optional[CalendarSpec],
) -> List[Tuple[date, str, float, float]]:
    dates = [r["early_start"] for r in result.activities.values() if r.get("early_start")]
    finishes = [r["early_finish"] for r in result.activities.values() if r.get("early_finish")]
    if not dates or not finishes:
        return []
    start, end = min(dates), max(finishes)
    demand = _daily_demand(result.activities, assignments, resources, calendars, default_cal, start, end)
    rows = []
    for (day, rid), qty in sorted(demand.items()):
        res = resources.get(rid)
        if res and qty > float(res.max_units_per_day or 0) + 1e-6:
            rows.append((day, rid, qty, float(res.max_units_per_day or 0)))
    return rows


def _find_overload(
    result,
    assignments: List[PlanResourceAssignment],
    resources: Dict[str, PlanResource],
    calendars: Dict[str, CalendarSpec],
    default_cal: Optional[CalendarSpec],
    touched: Set[str],
) -> Optional[Tuple[date, str, List[str]]]:
    dates = [r["early_start"] for r in result.activities.values() if r.get("early_start")]
    finishes = [r["early_finish"] for r in result.activities.values() if r.get("early_finish")]
    if not dates or not finishes:
        return None
    start, end = min(dates), max(finishes)
    demand = _daily_demand(result.activities, assignments, resources, calendars, default_cal, start, end)
    overloaded = []
    for (day, rid), qty in demand.items():
        res = resources.get(rid)
        if res and qty > float(res.max_units_per_day or 0) + 1e-6:
            overloaded.append((day, rid))
    for day, rid in sorted(overloaded):
        contributors = []
        for asg in assignments:
            if asg.resource_id != rid:
                continue
            res_act = result.activities.get(asg.activity_id)
            if not res_act or res_act.get("status") != "not_started":
                continue
            start_date, finish_date = res_act.get("early_start"), res_act.get("early_finish")
            if not start_date or not finish_date or not (start_date <= day <= finish_date):
                continue
            cal = calendars.get(res_act.get("calendar_id") or "") or default_cal
            if cal is not None and not cal.is_working(day) and res_act.get("duration_days", 0) > 0:
                continue
            contributors.append(asg.activity_id)
        contributors = list(dict.fromkeys(contributors))
        if contributors:
            return day, rid, contributors
    return None


def _levelling_summary(result, overload_rows) -> dict:
    return {
        "project_start": result.project_start,
        "project_finish": result.project_finish,
        "critical_count": result.critical_count,
        "negative_float_count": result.negative_float_count,
        "overallocation_count": len(overload_rows) if isinstance(overload_rows, list) else 0,
    }


# =========================================================================== #
# Cost loading & EVM
# =========================================================================== #
def _project_financials(db: Session, company_id: str, project_id: str) -> dict:
    """Pull actual expenses and commitments from the existing commercial modules."""
    expense_rows = db.execute(
        select(Expense.budget_item_id, Expense.amount, Expense.expense_date).where(
            Expense.company_id == company_id,
            Expense.project_id == project_id,
            Expense.status.in_(["approved", "paid"]),
        )
    ).all()
    actual_by_item: Dict[str, Decimal] = {}
    actual_by_date: Dict[date, Decimal] = {}
    unallocated_expense = ZERO
    for item_id, amount, exp_date in expense_rows:
        amount = q(amount)
        actual_by_date[exp_date] = actual_by_date.get(exp_date, ZERO) + amount
        if item_id:
            actual_by_item[item_id] = actual_by_item.get(item_id, ZERO) + amount
        else:
            unallocated_expense += amount
    committed = q(
        db.scalar(
            select(func.coalesce(func.sum(Commitment.amount), 0)).where(
                Commitment.company_id == company_id,
                Commitment.project_id == project_id,
                Commitment.status.in_(["open", "partially_invoiced"]),
            )
        )
    )
    lpo_total = q(
        db.scalar(
            select(func.coalesce(func.sum(LPO.total_amount), 0)).where(
                LPO.company_id == company_id,
                LPO.project_id == project_id,
                LPO.status.in_(["approved", "issued"]),
            )
        )
    )
    return {
        "actual_by_item": actual_by_item,
        "actual_by_date": actual_by_date,
        "unallocated_expense": unallocated_expense,
        "total_actual": q(sum(actual_by_date.values(), ZERO)),
        "committed": committed,
        "lpo_total": lpo_total,
    }


def cost_loading(db: Session, company_id: str, project: Project) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    acts = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == company_id, PlanActivity.project_id == project.id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    act_map = {a.id: a for a in acts}
    allocations = db.scalars(
        select(PlanCostAllocation)
        .where(
            PlanCostAllocation.company_id == company_id,
            PlanCostAllocation.project_id == project.id,
        )
        .order_by(PlanCostAllocation.created_at.asc())
    ).all()
    budget_rows = db.execute(
        select(BudgetItem, Budget)
        .join(Budget, Budget.id == BudgetItem.budget_id)
        .where(Budget.company_id == company_id, Budget.project_id == project.id)
        .order_by(Budget.created_at.desc(), BudgetItem.sort_order.asc(), BudgetItem.code.asc())
    ).all()
    budget_items = {}
    for item, budget in budget_rows:
        budget_items[item.id] = {
            "id": item.id,
            "code": item.code,
            "description": item.description,
            "category": item.category,
            "unit": item.unit,
            "quantity": float(item.quantity or 0),
            "rate": float(item.rate or 0),
            "amount": float(item.amount or 0),
            "budget_id": budget.id,
            "budget_name": budget.name,
            "budget_status": budget.status,
            "budget_version": budget.version,
        }
    fin = _project_financials(db, company_id, project.id)
    actual_by_item: Dict[str, Decimal] = fin["actual_by_item"]
    # Allocations sharing the same BOQ line split that line's approved actuals pro-rata.
    alloc_sum_by_item: Dict[str, Decimal] = {}
    for row in allocations:
        if row.budget_item_id:
            alloc_sum_by_item[row.budget_item_id] = alloc_sum_by_item.get(row.budget_item_id, ZERO) + q(row.amount)
    actual_by_alloc: Dict[str, Decimal] = {}
    allocated_items: Set[str] = set()
    for row in allocations:
        item_id = row.budget_item_id
        if not item_id:
            actual_by_alloc[row.id] = ZERO
            continue
        allocated_items.add(item_id)
        share = (q(row.amount) / alloc_sum_by_item[item_id]) if alloc_sum_by_item[item_id] else ZERO
        actual_by_alloc[row.id] = q(actual_by_item.get(item_id, ZERO) * share)
    activity_actual: Dict[str, Decimal] = {}
    for row in allocations:
        activity_actual[row.activity_id] = activity_actual.get(row.activity_id, ZERO) + actual_by_alloc.get(row.id, ZERO)

    allocation_rows = []
    activity_rollup = []
    total_planned = ZERO
    total_actual_activity = ZERO
    for act in acts:
        act_allocs = [a for a in allocations if a.activity_id == act.id]
        act_planned = sum((q(a.amount) for a in act_allocs), ZERO)
        # Sync budgeted cost on the activity only when allocations exist, else keep manual figure.
        if act_allocs or q(act.budgeted_cost) == ZERO:
            if q(act.budgeted_cost) != act_planned:
                act.budgeted_cost = act_planned
        planned = q(act.budgeted_cost)
        actual = activity_actual.get(act.id, ZERO)
        if q(act.actual_cost) != actual:
            act.actual_cost = actual
        total_planned += planned
        total_actual_activity += actual
        if planned > 0 or actual > 0 or act_allocs:
            activity_rollup.append(
                {
                    "activity_id": act.id,
                    "code": act.code,
                    "name": act.name,
                    "wbs_id": act.wbs_id,
                    "planned_cost": float(planned),
                    "actual_cost": float(actual),
                    "percent_complete": float(act.percent_complete or 0),
                    "allocation_count": len(act_allocs),
                    "budgeted_cost": float(planned),
                    "status": act.status,
                }
            )
    for row in allocations:
        act = act_map.get(row.activity_id)
        item = budget_items.get(row.budget_item_id or "")
        allocation_rows.append(
            {
                "id": row.id,
                "project_id": row.project_id,
                "activity_id": row.activity_id,
                "activity_code": act.code if act else "",
                "activity_name": act.name if act else "",
                "budget_item_id": row.budget_item_id,
                "budget_item_code": item["code"] if item else "",
                "budget_item_description": item["description"] if item else "",
                "cost_type": row.cost_type,
                "description": row.description,
                "amount": float(row.amount or 0),
                "actual_cost": float(actual_by_alloc.get(row.id, ZERO)),
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )
    # Unallocated actuals are whatever project actuals the allocation split did
    # not absorb (unmapped BOQ lines, unlinked expenses, or per-share rounding).
    unallocated = q(fin["total_actual"] - total_actual_activity)
    if abs(unallocated) < Decimal("0.05"):
        unallocated = ZERO
    total_actual = total_actual_activity + unallocated
    totals = {
        "planned_cost": float(total_planned),
        "actual_cost": float(total_actual),
        "mapped_actual_cost": float(total_actual_activity),
        "unallocated_actual_cost": float(unallocated),
        "committed_cost": float(fin["committed"]),
        "lpo_total": float(fin["lpo_total"]),
        "forecast_cost": float(q(total_actual + max(total_planned - total_actual, ZERO))),
        "variance": float(q(total_planned - total_actual)),
        "allocation_count": len(allocations),
        "activity_count": len([a for a in acts if q(a.budgeted_cost) > 0]),
    }
    return {
        "allocations": allocation_rows,
        "activities": activity_rollup,
        "all_activities": [
            {
                "id": a.id,
                "code": a.code,
                "name": a.name,
                "budgeted_cost": float(a.budgeted_cost or 0),
                "duration_days": a.duration_days,
                "early_start": a.early_start,
                "early_finish": a.early_finish,
            }
            for a in acts
        ],
        "budget_items": list(budget_items.values()),
        "totals": totals,
        "note": "Mapped actuals come from approved/paid expenses linked to the BOQ item. Unmapped BOQ lines and expenses are shown separately.",
    }


def _activity_cost_rows(db: Session, company_id: str, project: Project) -> Tuple[List[dict], dict]:
    """Return per-activity cost loading with baseline/current planned dates and actuals."""
    cost = cost_loading(db, company_id, project)
    acts = {
        a.id: a
        for a in db.scalars(
            select(PlanActivity).where(
                PlanActivity.company_id == company_id, PlanActivity.project_id == project.id
            )
        ).all()
    }
    primary = primary_baseline(db, company_id, project.id)
    base_dates: Dict[str, Tuple[Optional[date], Optional[date]]] = {}
    if primary:
        for row in snapshot_baseline(db, primary):
            base_dates[row.source_activity_id] = (row.start_date, row.finish_date)
    by_activity: Dict[str, dict] = {}
    for row in cost["activities"]:
        act = acts.get(row["activity_id"])
        if not act:
            continue
        planned_start, planned_finish = base_dates.get(act.id, (act.early_start, act.early_finish))
        by_activity[act.id] = {
            **row,
            "planned_start": planned_start,
            "planned_finish": planned_finish,
            "scheduled_start": act.early_start,
            "scheduled_finish": act.early_finish,
            "status": act.status,
            "percent_complete": float(act.percent_complete or 0),
            "duration_days": act.duration_days,
            "calendar_id": act.calendar_id,
            "actual_cost": row["actual_cost"],
        }
    return list(by_activity.values()), cost["totals"]


def _spread_cost_over_activity(
    planned_start: Optional[date],
    planned_finish: Optional[date],
    duration_days: int,
    amount: Decimal,
    cal: Optional[CalendarSpec],
    calendar_map: Dict[str, CalendarSpec],
    calendar_id: Optional[str],
    default_cal: Optional[CalendarSpec],
) -> Dict[date, Decimal]:
    """Spread amount evenly across planned working days. Returns date -> amount."""
    if amount == 0 or planned_start is None or planned_finish is None:
        return {}
    c = cal or calendar_map.get(calendar_id or "") or default_cal
    if c is None:
        days = max(1, (planned_finish - planned_start).days + 1)
        day_list = [planned_start + timedelta(days=i) for i in range(days)]
    elif planned_finish == planned_start or duration_days <= 1:
        day_list = [c.on_or_after(planned_start)]
    else:
        day_list = c.working_days_between_dates(planned_start, planned_finish)
        if not day_list:
            day_list = [c.on_or_after(planned_start)]
    per_day = amount / Decimal(len(day_list))
    return {d: per_day for d in day_list}


def evm_data(
    db: Session,
    company_id: str,
    project: Project,
    as_of: Optional[date] = None,
    include_series: bool = True,
) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    data_date = as_of or settings.data_date or date.today()
    calendars = calendar_specs(db, company_id, project.id)
    default_cal = calendars.get(settings.default_calendar_id or "")
    rows, totals = _activity_cost_rows(db, company_id, project)
    fin = _project_financials(db, company_id, project.id)
    activity_evm = []
    planned_by_date: Dict[date, Decimal] = {}
    bac = ZERO
    pv = ZERO
    ev = ZERO
    mapped_ac = ZERO
    total_budget = ZERO
    for row in rows:
        cost = q(row["planned_cost"])
        total_budget += cost
        pct = max(0.0, min(100.0, float(row["percent_complete"] or 0)))
        if row["status"] == "completed":
            pct = 100.0
        earned = q(cost * Decimal(str(pct)) / Decimal("100"))
        spend = _spread_cost_over_activity(
            row["planned_start"],
            row["planned_finish"],
            int(row["duration_days"] or 0),
            cost,
            None,
            calendars,
            row.get("calendar_id"),
            default_cal,
        )
        act_pv = ZERO
        for day, amount in spend.items():
            planned_by_date[day] = planned_by_date.get(day, ZERO) + amount
            if day <= data_date:
                act_pv += amount
        act_pv = q(act_pv)
        act_ac = q(row["actual_cost"])
        bac += cost
        pv += act_pv
        ev += earned
        mapped_ac += act_ac
        activity_evm.append(
            {
                "activity_id": row["activity_id"],
                "code": row["code"],
                "name": row["name"],
                "budget": float(cost),
                "planned_value": float(act_pv),
                "earned_value": float(earned),
                "actual_cost": float(act_ac),
                "percent_complete": pct,
                "spi": round(float(earned) / float(act_pv), 4) if act_pv else None,
                "cpi": round(float(earned) / float(act_ac), 4) if act_ac else None,
                "planned_start": row["planned_start"],
                "planned_finish": row["planned_finish"],
                "status": row["status"],
            }
        )
    unallocated_ac = q(fin["total_actual"] - mapped_ac)
    if abs(unallocated_ac) < Decimal("0.05"):
        unallocated_ac = ZERO
    ac = q(fin["total_actual"])
    # If there are unallocated expenses but no mapped activity budget, keep AC
    # visible in project totals but EV remains budget-driven.
    bac = q(bac)
    pv = q(pv)
    ev = q(ev)
    spi = round(float(ev / pv), 4) if pv > 0 else 0.0
    cpi = round(float(ev / ac), 4) if ac > 0 else 0.0
    eac = q(bac / Decimal(str(cpi))) if cpi > 0 else q(ac + max(bac - ev, ZERO))
    etc = q(max(eac - ac, ZERO))
    vac = q(bac - eac)
    tcpi = round(float((bac - ev) / (bac - ac)), 4) if (bac - ac) != 0 else 0.0
    sv = q(ev - pv)
    cv = q(ev - ac)
    result = {
        "project_id": project.id,
        "data_date": data_date,
        "currency": project.currency or "USD",
        "bac": float(bac),
        "pv": float(pv),
        "ev": float(ev),
        "ac": float(ac),
        "sv": float(sv),
        "cv": float(cv),
        "spi": spi,
        "cpi": cpi,
        "eac": float(eac),
        "etc": float(etc),
        "vac": float(vac),
        "tcpi": tcpi,
        "percent_complete": round(float(ev / bac * 100), 2) if bac > 0 else 0.0,
        "percent_spent": round(float(ac / bac * 100), 2) if bac > 0 else 0.0,
        "mapped_actual_cost": float(mapped_ac),
        "unallocated_actual_cost": float(unallocated_ac),
        "committed_cost": totals["committed_cost"],
        "status": _evm_status(spi, cpi),
        "activities": activity_evm,
        "integration": {
            "total_budget_loaded": float(total_budget),
            "project_actual_expenses": float(fin["total_actual"]),
            "committed": float(fin["committed"]),
            "lpo_total": float(fin["lpo_total"]),
        },
    }

    # Approved progress history reconstructs historical earned value.
    from ...models import PlanProgressUpdate

    updates = db.scalars(
        select(PlanProgressUpdate)
        .where(
            PlanProgressUpdate.company_id == company_id,
            PlanProgressUpdate.project_id == project.id,
            PlanProgressUpdate.status == "approved",
        )
        .order_by(PlanProgressUpdate.period_date.asc(), PlanProgressUpdate.reviewed_at.asc())
    ).all()
    # Snapshot of percent complete per activity at each approved update date.
    progress_history: Dict[date, Dict[str, float]] = {}
    for upd in updates:
        entries = db.scalars(
            select(PlanProgressEntry).where(PlanProgressEntry.update_id == upd.id)
        ).all()
        day_map = progress_history.setdefault(upd.period_date, {})
        for e in entries:
            day_map[e.activity_id] = float(e.percent_complete or 0)

    if include_series:
        all_dates = set(planned_by_date.keys())
        all_dates.update(fin["actual_by_date"].keys())
        if all_dates:
            min_d = min(all_dates)
            max_d = max(all_dates)
        else:
            min_d = max_d = data_date
        if data_date > max_d:
            max_d = data_date
        bucket: Dict[str, dict] = {}
        # Build month buckets
        cursor = date(min_d.year, min_d.month, 1)
        last_bucket = date(max_d.year, max_d.month, 1)
        while cursor <= last_bucket:
            key = cursor.strftime("%Y-%m")
            bucket[key] = {"month": key, "pv": ZERO, "ac": ZERO, "planned": ZERO, "actual": ZERO}
            cursor = date(cursor.year + 1, 1, 1) if cursor.month == 12 else date(cursor.year, cursor.month + 1, 1)
        # if max_d before month end ensure final key exists
        bucket.setdefault(max_d.strftime("%Y-%m"), {"month": max_d.strftime("%Y-%m"), "pv": ZERO, "ac": ZERO, "planned": ZERO, "actual": ZERO})

        cum_pv = ZERO
        cum_ac = ZERO
        pv_dates = sorted(planned_by_date)
        ac_dates = sorted(fin["actual_by_date"])
        # Determine cumulative percent per activity by month end.
        sorted_updates = sorted(progress_history.items())

        def pct_as_of(activity_id: str, last_day: date, fallback: float) -> float:
            pct = 0.0
            found = False
            for d, mapping in sorted_updates:
                if d <= last_day:
                    if activity_id in mapping:
                        pct = mapping[activity_id]
                        found = True
                else:
                    break
            if not found and last_day >= data_date:
                return fallback
            return pct

        series = []
        import calendar as _calendar

        for key in sorted(bucket):
            year, month = [int(x) for x in key.split("-")]
            last_day = date(year, month, _calendar.monthrange(year, month)[1])
            cutoff = min(last_day, data_date) if month == data_date.month and year == data_date.year else last_day
            if last_day > data_date and month != data_date.strftime("%Y-%m"):
                cutoff = data_date if last_day > data_date and key > data_date.strftime("%Y-%m") else last_day
            # Plan curve accumulates over real dates up to month end; cap at data date for PV? PV is through data date.
            for d in pv_dates:
                if d.strftime("%Y-%m") == key:
                    bucket[key]["planned"] += planned_by_date[d]
                if d <= data_date and d.strftime("%Y-%m") == key:
                    bucket[key]["pv"] += planned_by_date[d]
            for d in ac_dates:
                if d.strftime("%Y-%m") == key:
                    bucket[key]["actual"] += fin["actual_by_date"][d]
                    bucket[key]["ac"] += fin["actual_by_date"][d]
            cum_pv += bucket[key]["pv"]
            cum_ac += bucket[key]["actual"]
            # Earned value at month end: latest approved update <= month end, else current if <= data date
            earned_point = ZERO
            for row in rows:
                cost = q(row["planned_cost"])
                if row["status"] == "completed" and last_day >= data_date:
                    pct = 100.0
                else:
                    pct_hist = pct_as_of(row["activity_id"], min(last_day, data_date), float(row["percent_complete"] or 0))
                    pct = pct_hist
                if last_day <= data_date:
                    earned_point += cost * Decimal(str(max(0.0, min(100.0, pct)))) / Decimal("100")
                else:
                    # future months carry current EV flat (forecast view)
                    pct = float(row["percent_complete"] or 0)
                    if row["status"] == "completed":
                        pct = 100.0
                    earned_point += cost * Decimal(str(pct)) / Decimal("100")
            series.append(
                {
                    "month": key,
                    "planned": float(q(bucket[key]["planned"])),
                    "actual": float(q(bucket[key]["actual"])),
                    "pv_cumulative": float(q(cum_pv)),
                    "ac_cumulative": float(q(cum_ac)),
                    "ev_cumulative": float(q(earned_point)),
                    "forecast_cumulative": float(q(max(cum_pv, earned_point))),
                }
            )
        result["series"] = series

        # Cash-flow forecast: planned monthly outflow + actuals by month.
        result["cash_flow"] = [
            {
                "month": point["month"],
                "planned": point["planned"],
                "actual": point["actual"],
                "forecast": point["planned"] if point["month"] > data_date.strftime("%Y-%m") else max(point["planned"], point["actual"]),
                "cumulative_planned": point["pv_cumulative"],
                "cumulative_actual": point["ac_cumulative"],
            }
            for point in series
        ]
    return result


def _evm_status(spi: float, cpi: float) -> str:
    if spi == 0 and cpi == 0:
        return "no_data"
    if spi >= 1 and cpi >= 1:
        return "on_track"
    if spi < 0.95 or cpi < 0.95:
        return "at_risk"
    return "watch"


def serialize_evm_snapshot(row: PlanEvmSnapshot) -> dict:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "snapshot_date": row.snapshot_date,
        "data_date": row.data_date,
        "bac": float(row.bac or 0),
        "pv": float(row.pv or 0),
        "ev": float(row.ev or 0),
        "ac": float(row.ac or 0),
        "sv": float(row.sv or 0),
        "cv": float(row.cv or 0),
        "spi": row.spi,
        "cpi": row.cpi,
        "eac": float(row.eac or 0),
        "etc": float(row.etc or 0),
        "vac": float(row.vac or 0),
        "tcpi": row.tcpi,
        "notes": row.notes,
        "created_by": row.created_by,
        "created_at": row.created_at,
    }
