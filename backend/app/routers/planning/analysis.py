from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import Body, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...database import get_db
from ...deps import CompanyContext, require_permission
from ...models import (
    PlanActivity,
    PlanBaseline,
    PlanDelayEvent,
    PlanDelayEventActivity,
    PlanRelationship,
    PlanScenario,
    PlanWbsNode,
)
from ...planning_schemas import (
    DelayEventIn,
    DelayEventUpdate,
    ScenarioIn,
    ScenarioUpdate,
)
from ...services.planning import analysis, controls
from ...services.planning.core import ensure_setup
from ...services.scheduling import SchedulingError
from . import router
from ._helpers import activity_or_404_ctx, audit_record, project_or_404_ctx


# =========================================================================== #
# Delay register, EOT, TIA
# =========================================================================== #
def _delay_or_404(db: Session, ctx, event_id: str) -> PlanDelayEvent:
    row = db.get(PlanDelayEvent, event_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Delay event not found")
    return row


def _next_delay_ref(db: Session, project_id: str) -> str:
    existing = set(
        db.scalars(select(PlanDelayEvent.ref_number).where(PlanDelayEvent.project_id == project_id)).all()
    )
    n = len(existing) + 1
    while f"D-{n:03d}" in existing:
        n += 1
    return f"D-{n:03d}"


def _replace_delay_links(db: Session, ctx, event: PlanDelayEvent, links):
    existing = db.scalars(
        select(PlanDelayEventActivity).where(PlanDelayEventActivity.delay_event_id == event.id)
    ).all()
    for row in existing:
        db.delete(row)
    db.flush()
    seen = set()
    for link in links or []:
        if link.activity_id in seen:
            continue
        seen.add(link.activity_id)
        act = activity_or_404_ctx(db, ctx, link.activity_id)
        if act.project_id != event.project_id:
            raise HTTPException(status_code=400, detail="Linked activity must belong to this project")
        db.add(
            PlanDelayEventActivity(
                company_id=ctx.company.id, delay_event_id=event.id,
                activity_id=link.activity_id, delay_days=link.delay_days, notes=link.notes,
            )
        )


@router.get("/projects/{project_id}/delay-events")
def list_delay_events(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    rows = db.scalars(
        select(PlanDelayEvent)
        .where(PlanDelayEvent.company_id == ctx.company.id, PlanDelayEvent.project_id == project_id)
        .order_by(PlanDelayEvent.event_date.desc(), PlanDelayEvent.created_at.desc())
    ).all()
    items = [analysis.serialize_delay_event(r, analysis.delay_links(db, r)) for r in rows]
    totals = {
        "count": len(items),
        "open_count": sum(1 for i in items if i["status"] not in ("closed", "rejected")),
        "eot_requested_total": sum(int(i["eot_requested"] or 0) for i in items),
        "eot_granted_total": sum(int(i["eot_granted"] or 0) for i in items),
        "cost_impact_total": float(sum(float(i["cost_impact"] or 0) for i in items)),
        "assessed_count": sum(1 for i in items if (i.get("analysis_result") or {}).get("delay_days") is not None and i.get("analysis_result")),
    }
    return {"items": items, "total": len(items), "totals": totals}


@router.post("/projects/{project_id}/delay-events", status_code=201)
def create_delay_event(
    project_id: str,
    payload: DelayEventIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    ref = payload.ref_number.strip() or _next_delay_ref(db, project_id)
    if db.scalars(
        select(PlanDelayEvent).where(
            PlanDelayEvent.project_id == project_id, PlanDelayEvent.ref_number == ref
        )
    ).first():
        raise HTTPException(status_code=409, detail=f"Delay event reference '{ref}' already exists")
    event = PlanDelayEvent(
        company_id=ctx.company.id, project_id=project_id, ref_number=ref, title=payload.title.strip(),
        description=payload.description, event_date=payload.event_date,
        start_date=payload.start_date, end_date=payload.end_date,
        event_type=payload.event_type, responsible_party=payload.responsible_party,
        status=payload.status, days_claimed=payload.days_claimed,
        eot_requested=payload.eot_requested, eot_granted=payload.eot_granted,
        eot_status=payload.eot_status, cost_impact=payload.cost_impact,
        created_by=ctx.user.id,
    )
    db.add(event)
    db.flush()
    if payload.links:
        _replace_delay_links(db, ctx, event, payload.links)
    db.flush()
    audit_record(db, ctx, request, "planning.delay_event_created", "delay_event", event.id, {
        "ref": event.ref_number, "title": event.title,
    })
    db.commit()
    return analysis.serialize_delay_event(event, analysis.delay_links(db, event))


@router.get("/delay-events/{event_id}")
def get_delay_event(
    event_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    event = _delay_or_404(db, ctx, event_id)
    return analysis.serialize_delay_event(event, analysis.delay_links(db, event))


@router.patch("/delay-events/{event_id}")
def update_delay_event(
    event_id: str,
    payload: DelayEventUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    event = _delay_or_404(db, ctx, event_id)
    data = payload.model_dump(exclude_unset=True)
    links = data.pop("links", None)
    if "ref_number" in data and data["ref_number"]:
        dup = db.scalars(
            select(PlanDelayEvent).where(
                PlanDelayEvent.project_id == event.project_id,
                PlanDelayEvent.ref_number == data["ref_number"],
                PlanDelayEvent.id != event.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="Delay event reference already exists")
    for key, value in data.items():
        if key in ("start_date", "end_date") or value is not None:
            setattr(event, key, value)
    if links is not None:
        _replace_delay_links(db, ctx, event, payload.links or [])
        event.analysis_result = {}
    db.flush()
    audit_record(db, ctx, request, "planning.delay_event_updated", "delay_event", event.id, {
        "fields": sorted(data.keys()),
    })
    db.commit()
    return analysis.serialize_delay_event(event, analysis.delay_links(db, event))


@router.delete("/delay-events/{event_id}", status_code=204)
def delete_delay_event(
    event_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    event = _delay_or_404(db, ctx, event_id)
    for row in db.scalars(
        select(PlanDelayEventActivity).where(PlanDelayEventActivity.delay_event_id == event.id)
    ).all():
        db.delete(row)
    db.flush()
    audit_record(db, ctx, request, "planning.delay_event_deleted", "delay_event", event.id, {"ref": event.ref_number})
    db.delete(event)
    db.commit()
    return None


@router.post("/delay-events/{event_id}/tia")
def run_tia_endpoint(
    event_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    event = _delay_or_404(db, ctx, event_id)
    project = project_or_404_ctx(db, ctx, event.project_id)
    try:
        result = analysis.run_tia(db, ctx.company.id, project, event)
    except SchedulingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit_record(db, ctx, request, "planning.tia_run", "delay_event", event.id, {
        "delay_days": result["delay_days"],
        "impacted_project_finish": result["impacted_project_finish"],
    })
    db.commit()
    return result


@router.get("/projects/{project_id}/delay-analysis")
def delay_analysis_project(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, changed = ensure_setup(db, ctx.company.id, project)
    if changed:
        db.commit()
    primary = controls.primary_baseline(db, ctx.company.id, project_id)
    compare = controls.compare_baseline(db, ctx.company.id, project, primary) if primary else None
    acts = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == ctx.company.id, PlanActivity.project_id == project_id)
        .order_by(PlanActivity.early_start.asc())
    ).all()
    events = db.scalars(
        select(PlanDelayEvent).where(PlanDelayEvent.project_id == project_id)
    ).all()
    current_critical = [
        {
            "id": a.id, "code": a.code, "name": a.name, "early_start": a.early_start,
            "early_finish": a.early_finish, "total_float": a.total_float,
            "status": a.status, "percent_complete": a.percent_complete,
        }
        for a in acts if a.is_critical and a.status != "completed"
    ]
    finishes = [a.early_finish for a in acts if a.early_finish]
    starts = [a.early_start for a in acts if a.early_start]
    return {
        "project_id": project_id,
        "data_date": settings.data_date,
        "current_project_start": min(starts) if starts else None,
        "current_project_finish": max(finishes) if finishes else None,
        "baseline": compare["baseline"] if compare else None,
        "summary": compare["summary"] if compare else {
            "baseline_project_finish": None,
            "current_project_finish": max(finishes) if finishes else None,
            "project_finish_variance_days": None,
            "added_count": 0, "removed_count": 0, "changed_count": 0,
            "critical_added": [], "critical_removed": [],
            "total_budget_variance": 0,
        },
        "rows": compare["rows"] if compare else [],
        "current_critical_path": current_critical,
        "delay_events": [analysis.serialize_delay_event(e) for e in events],
        "eot_summary": {
            "requested": sum(int(e.eot_requested or 0) for e in events),
            "granted": sum(int(e.eot_granted or 0) for e in events),
            "cost_impact": float(sum(float(e.cost_impact or 0) for e in events)),
        },
    }


# =========================================================================== #
# What-if and recovery scenarios
# =========================================================================== #
def _scenario_or_404(db: Session, ctx, scenario_id: str) -> PlanScenario:
    row = db.get(PlanScenario, scenario_id)
    if row is None or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return row


def _validate_scenario_baseline(db: Session, ctx, project_id: str, base_type: str, baseline_id):
    if base_type != "baseline" or not baseline_id:
        return
    baseline = db.get(PlanBaseline, baseline_id)
    if (
        baseline is None or baseline.company_id != ctx.company.id
        or baseline.project_id != project_id or baseline.status != "approved"
    ):
        raise HTTPException(status_code=400, detail="The base baseline must be an approved baseline for this project")


@router.get("/projects/{project_id}/scenarios")
def list_scenarios(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project_or_404_ctx(db, ctx, project_id)
    rows = db.scalars(
        select(PlanScenario)
        .where(PlanScenario.company_id == ctx.company.id, PlanScenario.project_id == project_id)
        .order_by(PlanScenario.created_at.desc())
    ).all()
    return {"items": [analysis.serialize_scenario(r) for r in rows], "total": len(rows)}


@router.post("/projects/{project_id}/scenarios", status_code=201)
def create_scenario(
    project_id: str,
    payload: ScenarioIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    name = payload.name.strip()
    if db.scalars(
        select(PlanScenario).where(PlanScenario.project_id == project_id, PlanScenario.name == name)
    ).first():
        raise HTTPException(status_code=409, detail="A scenario with that name already exists in this project")
    _validate_scenario_baseline(db, ctx, project_id, payload.base_type, payload.base_baseline_id)
    scenario = PlanScenario(
        company_id=ctx.company.id, project_id=project_id, name=name,
        description=payload.description, scenario_type=payload.scenario_type,
        base_type=payload.base_type, base_baseline_id=payload.base_baseline_id,
        adjustments=payload.adjustments, created_by=ctx.user.id,
    )
    db.add(scenario)
    db.flush()
    try:
        analysis.run_scenario(db, ctx.company.id, project, scenario)
    except SchedulingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    audit_record(db, ctx, request, "planning.scenario_created", "scenario", scenario.id, {
        "name": scenario.name, "forecast_finish": str(scenario.forecast_finish),
    })
    db.commit()
    return analysis.serialize_scenario(scenario)


@router.get("/scenarios/{scenario_id}")
def get_scenario(
    scenario_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    return analysis.serialize_scenario(_scenario_or_404(db, ctx, scenario_id))


@router.patch("/scenarios/{scenario_id}")
def update_scenario(
    scenario_id: str,
    payload: ScenarioUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    scenario = _scenario_or_404(db, ctx, scenario_id)
    project = project_or_404_ctx(db, ctx, scenario.project_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        dup = db.scalars(
            select(PlanScenario).where(
                PlanScenario.project_id == scenario.project_id,
                PlanScenario.name == data["name"],
                PlanScenario.id != scenario.id,
            )
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="A scenario with that name already exists in this project")
    base_type = data.get("base_type", scenario.base_type)
    base_baseline_id = data.get("base_baseline_id", scenario.base_baseline_id)
    if "base_baseline_id" in data or "base_type" in data:
        _validate_scenario_baseline(db, ctx, scenario.project_id, base_type, base_baseline_id)
    for key, value in data.items():
        if key == "base_baseline_id" or value is not None:
            setattr(scenario, key, value)
    if any(k in data for k in ("adjustments", "base_type", "base_baseline_id")):
        try:
            analysis.run_scenario(db, ctx.company.id, project, scenario)
        except SchedulingError as exc:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(exc))
    audit_record(db, ctx, request, "planning.scenario_updated", "scenario", scenario.id)
    db.commit()
    return analysis.serialize_scenario(scenario)


@router.delete("/scenarios/{scenario_id}", status_code=204)
def delete_scenario(
    scenario_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    scenario = _scenario_or_404(db, ctx, scenario_id)
    audit_record(db, ctx, request, "planning.scenario_deleted", "scenario", scenario.id, {"name": scenario.name})
    db.delete(scenario)
    db.commit()
    return None


@router.post("/scenarios/{scenario_id}/run")
def run_scenario_endpoint(
    scenario_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    scenario = _scenario_or_404(db, ctx, scenario_id)
    project = project_or_404_ctx(db, ctx, scenario.project_id)
    try:
        result = analysis.run_scenario(db, ctx.company.id, project, scenario)
    except SchedulingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit_record(db, ctx, request, "planning.scenario_run", "scenario", scenario.id, {
        "forecast_finish": str(scenario.forecast_finish), "delay_days": result["delay_days"],
    })
    db.commit()
    return analysis.serialize_scenario(scenario)


@router.post("/scenarios/{scenario_id}/promote")
def promote_scenario_endpoint(
    scenario_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    scenario = _scenario_or_404(db, ctx, scenario_id)
    project = project_or_404_ctx(db, ctx, scenario.project_id)
    try:
        result = analysis.promote_scenario(db, ctx.company.id, project, scenario, ctx.user.id)
    except SchedulingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    audit_record(db, ctx, request, "planning.scenario_promoted", "scenario", scenario.id, {
        "applied_adjustments": result["applied_adjustments"],
        "project_finish": str(result["project_finish"]),
    })
    db.commit()
    return result
