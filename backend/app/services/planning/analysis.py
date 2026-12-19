from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    PlanActivity,
    PlanBaseline,
    PlanBaselineActivity,
    PlanBaselineRelationship,
    PlanDelayEvent,
    PlanDelayEventActivity,
    PlanRelationship,
    PlanScenario,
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
from .controls import primary_baseline, snapshot_baseline
from .core import (
    build_schedule_inputs,
    calendar_specs,
    ensure_setup,
    run_engine_for_project,
    schedule_project,
)


def _iso(value):
    return value.isoformat() if isinstance(value, date) else value


def _date_from_iso(value) -> Optional[date]:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def serialize_delay_event(
    event: PlanDelayEvent, links: Optional[List[dict]] = None
) -> dict:
    return {
        "id": event.id,
        "project_id": event.project_id,
        "ref_number": event.ref_number,
        "title": event.title,
        "description": event.description,
        "event_date": event.event_date,
        "start_date": event.start_date,
        "end_date": event.end_date,
        "event_type": event.event_type,
        "responsible_party": event.responsible_party,
        "status": event.status,
        "days_claimed": event.days_claimed,
        "eot_requested": event.eot_requested,
        "eot_granted": event.eot_granted,
        "eot_status": event.eot_status,
        "cost_impact": float(event.cost_impact or 0),
        "analysis_result": event.analysis_result or {},
        "created_by": event.created_by,
        "created_at": event.created_at,
        "updated_at": event.updated_at,
        "activities": links or [],
    }


def delay_links(db: Session, event: PlanDelayEvent) -> List[dict]:
    rows = db.scalars(
        select(PlanDelayEventActivity).where(PlanDelayEventActivity.delay_event_id == event.id)
    ).all()
    act_map = {}
    if rows:
        acts = db.scalars(
            select(PlanActivity).where(PlanActivity.id.in_([r.activity_id for r in rows]))
        ).all()
        act_map = {a.id: a for a in acts}
    return [
        {
            "id": row.id,
            "activity_id": row.activity_id,
            "activity_code": act_map[row.activity_id].code if row.activity_id in act_map else "",
            "activity_name": act_map[row.activity_id].name if row.activity_id in act_map else "",
            "delay_days": row.delay_days,
            "notes": row.notes,
        }
        for row in rows
    ]


# =========================================================================== #
# Delay / Time Impact Analysis
# =========================================================================== #
def run_tia(db: Session, company_id: str, project: Project, event: PlanDelayEvent) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    act_inputs, rel_inputs, calendars, _ = build_schedule_inputs(db, company_id, project.id)
    default_cal_id = settings.default_calendar_id
    default_cal = calendars.get(default_cal_id or "") or next(iter(calendars.values()), None)
    options = ScheduleOptions(
        schedule_start=settings.schedule_start or project.start_date or date.today(),
        data_date=settings.data_date,
        must_finish_date=settings.must_finish_date,
        critical_float_threshold=settings.critical_float_threshold,
        near_critical_days=settings.near_critical_days,
    )
    base = run_cpm(act_inputs, rel_inputs, calendars, options, default_cal_id)
    links = db.scalars(
        select(PlanDelayEventActivity).where(PlanDelayEventActivity.delay_event_id == event.id)
    ).all()
    work = [ActivityInput(**{**a.__dict__}) for a in act_inputs]
    work_map = {a.id: a for a in work}
    affected = []
    for link in links:
        act = work_map.get(link.activity_id)
        if act is None:
            continue
        base_res = base.activities.get(act.id, {})
        if act.status == "completed":
            affected.append(
                {
                    "activity_id": act.id,
                    "code": act.code,
                    "name": act.name,
                    "delay_days": link.delay_days,
                    "impact_days": 0,
                    "note": "Completed activity — delay cannot be inserted into remaining work",
                }
            )
            continue
        integer_days = int(link.delay_days or 0)
        if integer_days <= 0:
            continue
        act_cal = calendars.get(act.calendar_id or "") or default_cal
        if act.activity_type == "milestone" or act.duration_days == 0:
            current = base_res.get("early_start")
            if current and act_cal:
                new_start = act_cal.add_workdays(current, integer_days)
                act.constraint_type = "SNET"
                act.constraint_date = new_start
            else:
                act.constraint_type = "SNET"
                act.constraint_date = options.schedule_start + timedelta(days=integer_days)
        elif act.status == "in_progress":
            current_remaining = base_res.get("remaining_duration")
            if current_remaining is None:
                current_remaining = act.remaining_duration if act.remaining_duration is not None else act.duration_days
            act.remaining_duration = max(0, int(current_remaining) + integer_days)
        else:
            act.duration_days = act.duration_days + integer_days
        affected.append(
            {
                "activity_id": act.id,
                "code": act.code,
                "name": act.name,
                "delay_days": integer_days,
                "impact_days": integer_days,
            }
        )
    impacted = run_cpm(work, rel_inputs, calendars, options, default_cal_id)
    if base.project_finish and impacted.project_finish and default_cal:
        slip = default_cal.diff_workdays(base.project_finish, impacted.project_finish)
    elif base.project_finish and impacted.project_finish:
        slip = (impacted.project_finish - base.project_finish).days
    else:
        slip = 0
    # Identify changed / new critical activities.
    base_crit = {aid for aid, r in base.activities.items() if r.get("is_critical")}
    new_crit = {aid for aid, r in impacted.activities.items() if r.get("is_critical")}
    code_by_id = {a.id: a.code for a in act_inputs}
    changed_rows = []
    for act in act_inputs:
        b = base.activities.get(act.id, {})
        i = impacted.activities.get(act.id, {})
        if not b or not i:
            continue
        shift = (
            default_cal.diff_workdays(b["early_start"], i["early_start"])
            if default_cal and b.get("early_start") and i.get("early_start")
            else 0
        )
        finish_shift = (
            default_cal.diff_workdays(b["early_finish"], i["early_finish"])
            if default_cal and b.get("early_finish") and i.get("early_finish")
            else 0
        )
        if shift or finish_shift:
            changed_rows.append(
                {
                    "activity_id": act.id,
                    "code": act.code,
                    "name": act.name,
                    "base_start": _iso(b.get("early_start")),
                    "base_finish": _iso(b.get("early_finish")),
                    "impacted_start": _iso(i.get("early_start")),
                    "impacted_finish": _iso(i.get("early_finish")),
                    "start_shift_days": shift,
                    "finish_shift_days": finish_shift,
                    "impacted_critical": bool(i.get("is_critical")),
                }
            )
    result = {
        "event_id": event.id,
        "ref_number": event.ref_number,
        "base_project_start": _iso(base.project_start),
        "base_project_finish": _iso(base.project_finish),
        "impacted_project_start": _iso(impacted.project_start),
        "impacted_project_finish": _iso(impacted.project_finish),
        "delay_days": slip,
        "base_critical_count": base.critical_count,
        "impacted_critical_count": impacted.critical_count,
        "total_delay_inserted": sum(int(l.delay_days or 0) for l in links),
        "affected_activities": affected,
        "changed_activities": changed_rows,
        "critical_added": sorted(code_by_id.get(aid, aid) for aid in (new_crit - base_crit)),
        "critical_removed": sorted(code_by_id.get(aid, aid) for aid in (base_crit - new_crit)),
        "warnings": impacted.warnings[:20],
        "note": "Time Impact Analysis is an analytical schedule calculation, not a contractual entitlement determination.",
        "analyzed_at": utcnow().isoformat(),
    }
    event.analysis_result = result
    db.flush()
    return result


# =========================================================================== #
# What-if / recovery scenarios
# =========================================================================== #
def serialize_scenario(row: PlanScenario) -> dict:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "description": row.description,
        "scenario_type": row.scenario_type,
        "base_type": row.base_type,
        "base_baseline_id": row.base_baseline_id,
        "status": row.status,
        "adjustments": row.adjustments or [],
        "result": row.result or {},
        "forecast_finish": row.forecast_finish,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _baseline_inputs(
    db: Session, company_id: str, baseline: PlanBaseline, fallback_cal_id: Optional[str]
) -> Tuple[List[ActivityInput], List[RelationshipInput]]:
    settings_rows = snapshot_baseline(db, baseline)
    acts = []
    for row in settings_rows:
        acts.append(
            ActivityInput(
                id=row.source_activity_id,
                duration_days=row.duration_days,
                calendar_id=fallback_cal_id,
                activity_type="milestone" if row.duration_days == 0 else "task",
                status="not_started",
                code=row.code,
                name=row.name,
            )
        )
    rels = []
    rel_rows = db.scalars(
        select(PlanBaselineRelationship).where(PlanBaselineRelationship.baseline_id == baseline.id)
    ).all()
    for rel in rel_rows:
        rels.append(
            RelationshipInput(
                id=rel.id,
                predecessor_id=rel.predecessor_id,
                successor_id=rel.successor_id,
                rel_type=rel.rel_type,
                lag_days=rel.lag_days,
            )
        )
    return acts, rels


def run_scenario(
    db: Session, company_id: str, project: Project, scenario: PlanScenario, persist: bool = True
) -> dict:
    settings, _ = ensure_setup(db, company_id, project)
    calendars = calendar_specs(db, company_id, project.id)
    default_cal_id = settings.default_calendar_id
    default_cal = calendars.get(default_cal_id or "") or next(iter(calendars.values()), None)
    options = ScheduleOptions(
        schedule_start=settings.schedule_start or project.start_date or date.today(),
        data_date=settings.data_date,
        must_finish_date=settings.must_finish_date,
        critical_float_threshold=settings.critical_float_threshold,
        near_critical_days=settings.near_critical_days,
    )
    base_act_inputs, base_rel_inputs, _, _ = build_schedule_inputs(db, company_id, project.id)
    baseline_id = scenario.base_baseline_id
    if scenario.base_type == "baseline":
        baseline = db.get(PlanBaseline, baseline_id) if baseline_id else primary_baseline(db, company_id, project.id)
        if baseline and baseline.company_id == company_id and baseline.status == "approved":
            base_act_inputs, base_rel_inputs = _baseline_inputs(db, company_id, baseline, default_cal_id)
            if baseline.data_date:
                options.data_date = baseline.data_date
            if baseline.project_start:
                options.schedule_start = baseline.project_start
    base_result = run_cpm(base_act_inputs, base_rel_inputs, calendars, options, default_cal_id)

    work_acts = [ActivityInput(**{**a.__dict__}) for a in base_act_inputs]
    work_rels = [RelationshipInput(**{**r.__dict__}) for r in base_rel_inputs]
    act_map = {a.id: a for a in work_acts}
    rel_map = {r.id: r for r in work_rels}
    adjustments = scenario.adjustments or []
    applied = []
    for adj in adjustments:
        kind = adj.get("kind") or "activity"
        cycle = dict(adj)
        if kind == "activity" or (kind not in ("relationship", "global") and adj.get("activity_id")):
            act = act_map.get(adj.get("activity_id"))
            if act is None:
                cycle["skipped"] = "Activity not found in base programme"
                applied.append(cycle)
                continue
            base_res = base_result.activities.get(act.id, {})
            cal = calendars.get(act.calendar_id or "") or default_cal
            dur_delta = int(adj.get("duration_delta") or 0)
            if dur_delta:
                if act.activity_type == "milestone":
                    cycle["skipped"] = "Milestones have zero duration; use a start shift instead"
                elif act.status == "completed":
                    cycle["skipped"] = "Completed activity duration cannot be changed in a scenario"
                elif act.status == "in_progress":
                    current = base_res.get("remaining_duration") or 0
                    new_remaining = max(1 if dur_delta >= 0 else 0, int(current) + dur_delta)
                    act.remaining_duration = max(0, new_remaining)
                else:
                    act.duration_days = max(0, act.duration_days + dur_delta)
            shift_days = int(adj.get("start_shift_days") or 0)
            if shift_days:
                if act.status == "completed":
                    cycle["skipped"] = "Completed activity cannot be moved in a scenario"
                else:
                    if act.status == "in_progress":
                        current_start = base_res.get("scheduled_start") or base_res.get("early_start")
                    else:
                        current_start = base_res.get("early_start")
                    if current_start and cal:
                        target = cal.add_workdays(current_start, shift_days)
                        if shift_days > 0:
                            existing = _date_from_iso(act.constraint_date) if act.constraint_type == "SNET" else None
                            if existing is None or target > existing:
                                act.constraint_type = "SNET"
                                act.constraint_date = target
                        else:
                            # Negative shift pulls start earlier only if logic permits.
                            act.constraint_type = "SNET"
                            act.constraint_date = target
                            cycle["note"] = "Early shift is limited by predecessor logic and the schedule start"
            applied.append(cycle)
        elif kind == "relationship":
            rel = rel_map.get(adj.get("relationship_id"))
            if rel is None:
                cycle["skipped"] = "Relationship not found in base programme"
                applied.append(cycle)
                continue
            rel.lag_days = rel.lag_days + int(adj.get("lag_delta") or adj.get("lag_days") or 0)
            applied.append(cycle)
        elif kind == "global":
            pass

    scenario_result = run_cpm(work_acts, work_rels, calendars, options, default_cal_id)
    if base_result.project_finish and scenario_result.project_finish and default_cal:
        slip = default_cal.diff_workdays(base_result.project_finish, scenario_result.project_finish)
    elif base_result.project_finish and scenario_result.project_finish:
        slip = (scenario_result.project_finish - base_result.project_finish).days
    else:
        slip = 0

    rows = []
    for act in work_acts:
        b = base_result.activities.get(act.id, {})
        s = scenario_result.activities.get(act.id, {})
        if not b or not s:
            continue
        start_var = (
            default_cal.diff_workdays(b["early_start"], s["early_start"])
            if default_cal and b.get("early_start") and s.get("early_start")
            else 0
        )
        finish_var = (
            default_cal.diff_workdays(b["early_finish"], s["early_finish"])
            if default_cal and b.get("early_finish") and s.get("early_finish")
            else 0
        )
        rows.append(
            {
                "activity_id": act.id,
                "code": act.code,
                "name": act.name,
                "base_duration": b.get("duration_days"),
                "scenario_duration": s.get("duration_days"),
                "base_start": _iso(b.get("early_start")),
                "base_finish": _iso(b.get("early_finish")),
                "scenario_start": _iso(s.get("early_start")),
                "scenario_finish": _iso(s.get("early_finish")),
                "start_variance_days": start_var,
                "finish_variance_days": finish_var,
                "base_float": b.get("total_float"),
                "scenario_float": s.get("total_float"),
                "base_critical": bool(b.get("is_critical")),
                "scenario_critical": bool(s.get("is_critical")),
            }
        )
    base_crit = {aid for aid, r in base_result.activities.items() if r.get("is_critical")}
    scen_crit = {aid for aid, r in scenario_result.activities.items() if r.get("is_critical")}
    code_by_id = {a.id: a.code for a in work_acts}
    result = {
        "base_project_start": _iso(base_result.project_start),
        "base_project_finish": _iso(base_result.project_finish),
        "project_start": _iso(scenario_result.project_start),
        "project_finish": _iso(scenario_result.project_finish),
        "forecast_finish": _iso(scenario_result.project_finish),
        "delay_days": slip,
        "base_critical_count": base_result.critical_count,
        "critical_count": scenario_result.critical_count,
        "negative_float_count": scenario_result.negative_float_count,
        "critical_added": sorted(code_by_id.get(aid, aid) for aid in (scen_crit - base_crit)),
        "critical_removed": sorted(code_by_id.get(aid, aid) for aid in (base_crit - scen_crit)),
        "adjustments": applied,
        "activities": rows,
        "warnings": scenario_result.warnings[:20],
        "run_at": utcnow().isoformat(),
    }
    if persist:
        scenario.result = result
        scenario.forecast_finish = scenario_result.project_finish
        db.flush()
    return result


def promote_scenario(
    db: Session, company_id: str, project: Project, scenario: PlanScenario, user_id: Optional[str]
) -> dict:
    """Apply a scenario's adjustments to the live programme."""
    settings, _ = ensure_setup(db, company_id, project)
    # Compute the base schedule referenced by the scenario before mutating.
    base_result, _, calendars = run_engine_for_project(db, company_id, project.id)
    default_cal_id = settings.default_calendar_id
    default_cal = calendars.get(default_cal_id or "") or next(iter(calendars.values()), None)
    adjustments = scenario.adjustments or []
    applied_count = 0
    for adj in adjustments:
        kind = adj.get("kind") or "activity"
        if kind == "activity" or (kind not in ("relationship", "global") and adj.get("activity_id")):
            act = db.get(PlanActivity, adj.get("activity_id"))
            if act is None or act.company_id != company_id or act.project_id != project.id:
                continue
            if act.status == "completed":
                continue
            dur_delta = int(adj.get("duration_delta") or 0)
            if dur_delta:
                if act.activity_type == "milestone":
                    pass
                elif act.status == "in_progress":
                    current = act.remaining_duration if act.remaining_duration is not None else max(0, int(round(act.duration_days * (1 - act.percent_complete / 100))))
                    act.remaining_duration = max(0, int(current) + dur_delta)
                    act.duration_days = max(1, act.duration_days + max(dur_delta, 0)) if dur_delta > 0 else act.duration_days
                else:
                    act.duration_days = max(0, act.duration_days + dur_delta)
            shift_days = int(adj.get("start_shift_days") or 0)
            if shift_days:
                base_res = base_result.activities.get(act.id)
                if base_res and base_res.get("early_start"):
                    cal = calendars.get(act.calendar_id or "") or default_cal
                    current_start = base_res.get("scheduled_start") if act.status == "in_progress" else base_res.get("early_start")
                    if current_start and cal:
                        target = cal.add_workdays(current_start, shift_days)
                        act.constraint_type = "SNET"
                        act.constraint_date = target
            applied_count += 1
        elif kind == "relationship":
            rel = db.get(PlanRelationship, adj.get("relationship_id"))
            if rel is None or rel.company_id != company_id or rel.project_id != project.id:
                continue
            rel.lag_days = rel.lag_days + int(adj.get("lag_delta") or adj.get("lag_days") or 0)
            applied_count += 1
    scenario.status = "active"
    scenario.updated_at = utcnow()
    result, _settings, _run = schedule_project(
        db, company_id, project.id, trigger="scenario_promoted", user_id=user_id
    )
    db.flush()
    return {
        "applied_adjustments": applied_count,
        "project_finish": result.project_finish,
        "scenario": serialize_scenario(scenario),
    }
