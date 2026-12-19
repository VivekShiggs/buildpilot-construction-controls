from __future__ import annotations

import csv
import io
import zipfile
from xml.etree import ElementTree as ET

import pytest

from tests.conftest import create_budget, register

MON = "2026-01-05"
TUE = "2026-01-06"
WED = "2026-01-07"
THU = "2026-01-08"
FRI = "2026-01-09"
NEXT_MON = "2026-01-12"
NEXT_TUE = "2026-01-13"
NEXT_WED = "2026-01-14"
NEXT_THU = "2026-01-15"


def make_project(client, headers, code="PLN-C1", name="Controls Tower"):
    response = client.post(
        "/api/projects",
        json={
            "name": name,
            "code": code,
            "description": "Planning controls test project",
            "client_name": "Test Client",
            "location": "Testville",
            "status": "active",
            "start_date": MON,
            "end_date": "2026-06-30",
            "contract_value": 500000,
            "progress": 0,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_activity(client, headers, project_id, **overrides):
    payload = {"name": "Activity", "duration_days": 1}
    payload.update(overrides)
    response = client.post(
        f"/api/planning/projects/{project_id}/activities", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_relationship(client, headers, project_id, predecessor_id, successor_id, **overrides):
    payload = {
        "predecessor_id": predecessor_id,
        "successor_id": successor_id,
        "rel_type": "FS",
        "lag_days": 0,
    }
    payload.update(overrides)
    response = client.post(
        f"/api/planning/projects/{project_id}/relationships", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_resource(client, headers, project_id, **overrides):
    payload = {"code": "LAB-01", "name": "Steel fixers", "resource_type": "labour"}
    payload.update(overrides)
    response = client.post(
        f"/api/planning/projects/{project_id}/resources", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def assign(client, headers, project_id, activity_id, resource_id, **overrides):
    payload = {"activity_id": activity_id, "resource_id": resource_id, "units_per_day": 1}
    payload.update(overrides)
    response = client.post(
        f"/api/planning/projects/{project_id}/assignments", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_budget_item(client, headers, budget_id, **overrides):
    payload = {
        "code": "01.10",
        "description": "Concrete",
        "category": "Materials",
        "unit": "m3",
        "quantity": 10,
        "rate": 100,
    }
    payload.update(overrides)
    response = client.post(f"/api/budgets/{budget_id}/items", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return next(item for item in response.json()["items"] if item["code"] == payload["code"])


def create_expense(client, headers, project_id, amount=300, **overrides):
    payload = {
        "project_id": project_id,
        "description": "Concrete delivered",
        "category": "Materials",
        "amount": amount,
        "expense_date": TUE,
    }
    payload.update(overrides)
    response = client.post("/api/finance/expenses", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def submit_and_approve_expense(client, headers, expense_id):
    submitted = client.post(f"/api/finance/expenses/{expense_id}/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    return submitted.json()


# =========================================================================== #
# Resources, assignments, histogram, levelling
# =========================================================================== #
def test_resources_assignments_histogram_and_levelling(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    a = add_activity(client, headers, pid, name="Pour slab 1", duration_days=2)
    b = add_activity(client, headers, pid, name="Pour slab 2", duration_days=2)
    assert a["early_start"] == MON and a["early_finish"] == TUE
    assert b["early_start"] == MON and b["early_finish"] == TUE

    # Resource CRUD and validation.
    res = add_resource(
        client,
        headers,
        pid,
        code="LAB-01",
        name="Steel fixers",
        resource_type="labour",
        unit="hours",
        standard_rate=45,
        max_units_per_day=8,
    )
    assert res["code"] == "LAB-01"
    assert res["max_units_per_day"] == 8.0
    assert res["standard_rate"] == 45.0
    assert res["assignment_count"] == 0
    dup = client.post(
        f"/api/planning/projects/{pid}/resources",
        json={"code": "LAB-01", "name": "Duplicate"},
        headers=headers,
    )
    assert dup.status_code == 409
    bad_type = client.post(
        f"/api/planning/projects/{pid}/resources",
        json={"code": "X", "name": "Bad", "resource_type": "drone"},
        headers=headers,
    )
    assert bad_type.status_code == 422
    patched = client.patch(
        f"/api/planning/resources/{res['id']}",
        json={"name": "Steel fixing crew", "standard_rate": 50, "notes": "2 gangs"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Steel fixing crew"
    assert patched.json()["standard_rate"] == 50.0

    # Assignments.
    asg_a = assign(client, headers, pid, a["id"], res["id"], units_per_day=6)
    assert asg_a["activity_code"] == a["code"]
    assert asg_a["resource_name"] == "Steel fixing crew"
    assert asg_a["units_per_day"] == 6.0
    asg_b = assign(client, headers, pid, b["id"], res["id"], units_per_day=6)
    dup_asg = client.post(
        f"/api/planning/projects/{pid}/assignments",
        json={"activity_id": a["id"], "resource_id": res["id"]},
        headers=headers,
    )
    assert dup_asg.status_code == 409
    asg_patch = client.patch(
        f"/api/planning/assignments/{asg_b['id']}", json={"units_per_day": 4}, headers=headers
    )
    assert asg_patch.status_code == 200
    assert asg_patch.json()["units_per_day"] == 4.0
    listing = client.get(f"/api/planning/projects/{pid}/assignments", headers=headers).json()
    assert listing["total"] == 2
    assert {i["activity_code"] for i in listing["items"]} == {a["code"], b["code"]}
    resources = client.get(f"/api/planning/projects/{pid}/resources", headers=headers).json()
    assert resources["total"] == 1
    assert resources["items"][0]["assignment_count"] == 2

    # Day histogram: 6 + 4 = 10 units/day against capacity 8 => overloaded by 2.
    hist = client.get(
        f"/api/planning/projects/{pid}/resources/histogram",
        params={"granularity": "day", "start": MON, "end": NEXT_MON},
        headers=headers,
    )
    assert hist.status_code == 200, hist.text
    data = hist.json()
    assert data["summary"]["resource_count"] == 1
    assert data["summary"]["assignment_count"] == 2
    assert data["summary"]["overallocation_count"] == 2
    assert data["summary"]["overallocated_resources"] == [res["id"]]
    day_periods = {p["period"]: p for p in data["periods"]}
    assert day_periods[MON]["demand"][res["id"]] == 10.0
    assert day_periods[TUE]["demand"][res["id"]] == 10.0
    assert day_periods.get(THU, {}).get("demand", {}).get(res["id"], 0) == 0
    assert all(o["over_by"] == 2.0 and o["available"] == 8.0 for o in data["overallocations"])
    assert data["periods"][0]["totals"]["labour"] == 10.0

    # Week histogram averages demand across the 5-day week.
    week_hist = client.get(
        f"/api/planning/projects/{pid}/resources/histogram",
        params={"granularity": "week", "start": MON, "end": FRI},
        headers=headers,
    ).json()
    assert week_hist["summary"]["granularity"] == "week"
    assert len(week_hist["periods"]) == 1
    assert week_hist["periods"][0]["label"] == MON
    assert week_hist["periods"][0]["demand"][res["id"]] == 4.0

    # Preview must not mutate live constraints.
    preview = client.post(f"/api/planning/projects/{pid}/levelling/preview", headers=headers)
    assert preview.status_code == 200, preview.text
    pv = preview.json()
    assert pv["before"]["overallocation_count"] > 0
    assert pv["after"]["overallocation_count"] == 0
    assert len(pv["adjustments"]) >= 1
    assert all(adj["delay_days"] >= 0 for adj in pv["adjustments"])
    untouched = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    assert untouched["constraint_type"] is None

    # Apply levelling: constraints written, schedule and histogram updated.
    applied = client.post(f"/api/planning/projects/{pid}/levelling/apply", headers=headers)
    assert applied.status_code == 200, applied.text
    ap = applied.json()
    assert ap["applied_count"] == len(pv["adjustments"]) >= 1
    assert ap["run"]["trigger"] == "levelling_applied"
    assert ap["project_finish"] > TUE
    adjusted_acts = [
        client.get(f"/api/planning/activities/{aid}", headers=headers).json()
        for aid in (a["id"], b["id"])
    ]
    assert any(act["constraint_type"] == "SNET" for act in adjusted_acts)
    assert all(act["early_start"] != MON or act["early_finish"] == TUE for act in adjusted_acts)
    after_hist = client.get(
        f"/api/planning/projects/{pid}/resources/histogram",
        params={"granularity": "day", "start": MON, "end": NEXT_MON},
        headers=headers,
    ).json()
    assert after_hist["summary"]["overallocation_count"] == 0
    assert after_hist["overallocations"] == []
    second_preview = client.post(
        f"/api/planning/projects/{pid}/levelling/preview", headers=headers
    ).json()
    assert second_preview["adjustments"] == []

    # Deleting the assignment clears demand, deleting the resource cascades.
    assert (
        client.delete(f"/api/planning/assignments/{asg_a['id']}", headers=headers).status_code == 204
    )
    remaining = client.get(f"/api/planning/projects/{pid}/assignments", headers=headers).json()
    assert remaining["total"] == 1
    assert (
        client.delete(f"/api/planning/resources/{res['id']}", headers=headers).status_code == 204
    )
    assert client.get(f"/api/planning/projects/{pid}/assignments", headers=headers).json()["total"] == 0
    assert (
        client.get(f"/api/planning/projects/{pid}/resources/histogram", headers=headers).status_code
        == 200
    )


# =========================================================================== #
# Cost loading, EVM, cash flow, snapshots
# =========================================================================== #
def test_cost_loading_boq_expenses_evm_cashflow_and_snapshots(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    budget = create_budget(client, headers, pid)
    item1 = add_budget_item(client, headers, budget["id"], code="01.10", description="Concrete", quantity=10, rate=100)
    item2 = add_budget_item(client, headers, budget["id"], code="02.10", description="Rebar", quantity=5, rate=200)
    assert item1["amount"] == 1000 and item2["amount"] == 1000

    a = add_activity(client, headers, pid, name="Pour slab", duration_days=3)
    b = add_activity(client, headers, pid, name="Strip formwork", duration_days=2)
    add_relationship(client, headers, pid, a["id"], b["id"])
    c = add_activity(client, headers, pid, name="Rebar fixing", duration_days=2)
    # b runs Thu-Fri due to logic; c starts Mon.

    # Allocate BOQ budget to activities.
    alloc_a = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={
            "activity_id": a["id"],
            "budget_item_id": item1["id"],
            "cost_type": "material",
            "description": "Concrete supply",
            "amount": 600,
        },
        headers=headers,
    )
    assert alloc_a.status_code == 201, alloc_a.text
    alloc_a = alloc_a.json()
    assert alloc_a["budget_item_code"] == "01.10"
    assert alloc_a["budget_item_description"] == "Concrete"
    alloc_b = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={
            "activity_id": b["id"],
            "budget_item_id": item1["id"],
            "cost_type": "labour",
            "description": "Formwork labour",
            "amount": 400,
        },
        headers=headers,
    )
    assert alloc_b.status_code == 201, alloc_b.text
    alloc_b = alloc_b.json()
    alloc_c = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={
            "activity_id": c["id"],
            "budget_item_id": item2["id"],
            "cost_type": "material",
            "description": "Rebar supply",
            "amount": 500,
        },
        headers=headers,
    )
    assert alloc_c.status_code == 201, alloc_c.text
    alloc_c = alloc_c.json()

    # Validation of cross-project references and bad payloads.
    other_project = make_project(client, headers, "PLN-C2", "Other Tower")
    other_act = add_activity(client, headers, other_project["id"], name="Other activity")
    cross_alloc = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={"activity_id": other_act["id"], "amount": 100},
        headers=headers,
    )
    assert cross_alloc.status_code == 400
    other_budget = create_budget(client, headers, other_project["id"])
    other_item = add_budget_item(client, headers, other_budget["id"], code="99.1", description="Other item")
    cross_item = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={"activity_id": a["id"], "budget_item_id": other_item["id"], "amount": 100},
        headers=headers,
    )
    assert cross_item.status_code == 400
    bad_amount = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={"activity_id": a["id"], "amount": -5},
        headers=headers,
    )
    assert bad_amount.status_code == 422

    # Activity budgeted cost syncs from allocations.
    a_live = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    assert a_live["budgeted_cost"] == 600.0

    # Approved expenses: one mapped to BOQ item 1, one unallocated.
    exp_mapped = create_expense(
        client, headers, pid, amount=300, budget_item_id=item1["id"], description="Concrete invoice"
    )
    approved = submit_and_approve_expense(client, headers, exp_mapped["id"])
    assert approved["status"] == "approved"
    exp_unalloc = create_expense(
        client, headers, pid, amount=100, description="Site sundries", expense_date=MON
    )
    assert submit_and_approve_expense(client, headers, exp_unalloc["id"])["status"] == "approved"
    # A draft expense must not count as actual cost.
    create_expense(client, headers, pid, amount=999, description="Draft not counted")

    loading = client.get(f"/api/planning/projects/{pid}/cost-loading", headers=headers)
    assert loading.status_code == 200, loading.text
    cl = loading.json()
    totals = cl["totals"]
    assert totals["planned_cost"] == 1500.0
    assert totals["allocation_count"] == 3
    assert totals["activity_count"] == 3
    # 300 maps across A/B in 600:400 proportion; 100 unallocated expense.
    assert totals["mapped_actual_cost"] == 300.0
    assert totals["unallocated_actual_cost"] == 100.0
    assert totals["actual_cost"] == 400.0
    assert totals["variance"] == 1100.0
    assert len(cl["budget_items"]) == 2
    by_act = {row["code"]: row for row in cl["activities"]}
    assert by_act[a["code"]]["planned_cost"] == 600.0
    assert by_act[a["code"]]["actual_cost"] == 180.0
    assert by_act[b["code"]]["actual_cost"] == 120.0
    assert by_act[c["code"]]["actual_cost"] == 0.0
    alloc_rows = {row["id"]: row for row in cl["allocations"]}
    assert alloc_rows[alloc_a["id"]]["actual_cost"] == 180.0
    assert alloc_rows[alloc_b["id"]]["actual_cost"] == 120.0
    assert alloc_rows[alloc_c["id"]]["actual_cost"] == 0.0
    assert cl["all_activities"][0]["budgeted_cost"] is not None

    # Approved baseline preserves the planned dates used for PV as work progresses.
    baseline_resp = client.post(
        f"/api/planning/projects/{pid}/baselines",
        json={"name": "Delivery baseline"},
        headers=headers,
    )
    assert baseline_resp.status_code == 201, baseline_resp.text
    baseline_id = baseline_resp.json()["id"]
    assert (
        client.post(f"/api/planning/baselines/{baseline_id}/approve", headers=headers).status_code
        == 200
    )

    # Approve progress for EVM as of Friday: A 50% with 2 days remaining, B complete.
    progress = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "weekly",
            "period_date": FRI,
            "entries": [
                {
                    "activity_id": a["id"],
                    "percent_complete": 50,
                    "actual_start": MON,
                    "remaining_duration": 2,
                },
                {
                    "activity_id": b["id"],
                    "percent_complete": 100,
                    "actual_start": THU,
                    "actual_finish": FRI,
                },
            ],
        },
        headers=headers,
    )
    assert progress.status_code == 201, progress.text
    up_id = progress.json()["id"]
    assert client.post(f"/api/planning/progress-updates/{up_id}/submit", headers=headers).status_code == 200
    approved_prog = client.post(f"/api/planning/progress-updates/{up_id}/approve", headers=headers)
    assert approved_prog.status_code == 200, approved_prog.text

    # EVM as of Friday: all baseline planned cost is PV; EV = 50% of A + 100% of B.
    evm_resp = client.get(
        f"/api/planning/projects/{pid}/evm", params={"as_of": FRI}, headers=headers
    )
    assert evm_resp.status_code == 200, evm_resp.text
    evm = evm_resp.json()
    assert evm["data_date"] == FRI
    assert evm["currency"] == project["currency"]
    assert evm["bac"] == 1500.0
    assert evm["pv"] == 1500.0
    assert evm["ev"] == 700.0
    assert evm["ac"] == 400.0
    assert evm["sv"] == -800.0
    assert evm["cv"] == 300.0
    assert evm["spi"] == pytest.approx(700 / 1500, abs=1e-4)
    assert evm["cpi"] == pytest.approx(700 / 400, abs=1e-4)
    assert evm["eac"] == pytest.approx(1500 / (700 / 400), rel=1e-3)
    assert evm["etc"] == pytest.approx(evm["eac"] - 400, rel=1e-3)
    assert evm["vac"] == pytest.approx(1500 - evm["eac"], rel=1e-3)
    assert evm["tcpi"] == pytest.approx((1500 - 700) / (1500 - 400), rel=1e-4)
    assert evm["percent_complete"] == pytest.approx(46.67, abs=0.01)
    assert evm["mapped_actual_cost"] == 300.0
    assert evm["unallocated_actual_cost"] == 100.0
    assert evm["integration"]["total_budget_loaded"] == 1500.0
    assert evm["integration"]["project_actual_expenses"] == 400.0
    assert evm["status"] == "at_risk"
    assert len(evm["activities"]) == 3
    evm_a = next(r for r in evm["activities"] if r["code"] == a["code"])
    assert evm_a["earned_value"] == 300.0 and evm_a["actual_cost"] == 180.0
    evm_b = next(r for r in evm["activities"] if r["code"] == b["code"])
    assert evm_b["earned_value"] == 400.0
    assert evm_b["percent_complete"] == 100.0
    # Without the series flag there is no S-curve payload.
    slim = client.get(
        f"/api/planning/projects/{pid}/evm",
        params={"as_of": FRI, "series": False},
        headers=headers,
    ).json()
    assert "series" not in slim

    # Cash flow S-curve.
    cf_resp = client.get(
        f"/api/planning/projects/{pid}/cash-flow", params={"as_of": FRI}, headers=headers
    )
    assert cf_resp.status_code == 200, cf_resp.text
    cf = cf_resp.json()
    assert cf["data_date"] == FRI
    assert cf["bac"] == 1500.0
    assert len(cf["series"]) >= 1
    jan = next(p for p in cf["series"] if p["month"] == "2026-01")
    assert jan["planned"] == 1500.0
    assert jan["pv_cumulative"] == 1500.0
    assert jan["actual"] == 400.0
    assert jan["ac_cumulative"] == 400.0
    assert jan["ev_cumulative"] == 700.0
    flow = next(p for p in cf["cash_flow"] if p["month"] == "2026-01")
    assert flow["planned"] == 1500.0 and flow["actual"] == 400.0

    # EVM snapshots persist point-in-time figures.
    snap_resp = client.post(
        f"/api/planning/projects/{pid}/evm/snapshots",
        json={"as_of": FRI, "notes": "Week 1 cut-off"},
        headers=headers,
    )
    assert snap_resp.status_code == 201, snap_resp.text
    snap = snap_resp.json()
    assert snap["bac"] == 1500.0 and snap["pv"] == 1500.0 and snap["ev"] == 700.0
    assert snap["spi"] == evm["spi"] and snap["notes"] == "Week 1 cut-off"
    snaps = client.get(f"/api/planning/projects/{pid}/evm/snapshots", headers=headers).json()
    assert snaps["total"] == 1
    evm_with_snaps = client.get(
        f"/api/planning/projects/{pid}/evm", params={"as_of": FRI, "series": False}, headers=headers
    ).json()
    assert len(evm_with_snaps["snapshots"]) == 1

    # Updating and deleting allocations keeps activity budget in sync.
    upd = client.patch(
        f"/api/planning/cost-allocations/{alloc_a['id']}",
        json={"amount": 700, "description": "Revised concrete"},
        headers=headers,
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["amount"] == 700.0
    assert (
        client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()["budgeted_cost"]
        == 700.0
    )
    loading2 = client.get(f"/api/planning/projects/{pid}/cost-loading", headers=headers).json()
    assert loading2["totals"]["planned_cost"] == 1600.0
    # 700:400 split of the 300 mapped expense.
    revised_a = next(r for r in loading2["allocations"] if r["id"] == alloc_a["id"])
    assert revised_a["actual_cost"] == pytest.approx(300 * 700 / 1100, abs=0.01)
    assert client.delete(f"/api/planning/cost-allocations/{alloc_c['id']}", headers=headers).status_code == 204
    loading3 = client.get(f"/api/planning/projects/{pid}/cost-loading", headers=headers).json()
    assert loading3["totals"]["planned_cost"] == 1100.0
    assert loading3["totals"]["allocation_count"] == 2
    assert (
        client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()["budgeted_cost"]
        == 0.0
    )


# =========================================================================== #
# Delay events, TIA, delay analysis
# =========================================================================== #
def test_delay_events_tia_and_delay_analysis(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]
    a = add_activity(client, headers, pid, name="Excavate", duration_days=3)
    b = add_activity(client, headers, pid, name="Footings", duration_days=2)
    c = add_activity(client, headers, pid, name="Backfill", duration_days=1)
    add_relationship(client, headers, pid, a["id"], b["id"])
    add_relationship(client, headers, pid, b["id"], c["id"])
    c = client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()
    assert c["early_start"] == NEXT_MON and c["early_finish"] == NEXT_MON

    # Approved baseline for comparison.
    baseline_resp = client.post(
        f"/api/planning/projects/{pid}/baselines",
        json={"name": "Contract baseline", "description": "Tender programme"},
        headers=headers,
    )
    assert baseline_resp.status_code == 201, baseline_resp.text
    baseline = baseline_resp.json()
    assert baseline["project_finish"] == NEXT_MON
    approved_base = client.post(
        f"/api/planning/baselines/{baseline['id']}/approve",
        json={"comment": "Accepted"},
        headers=headers,
    )
    assert approved_base.status_code == 200

    # Create a delay event linked to Excavate.
    event_resp = client.post(
        f"/api/planning/projects/{pid}/delay-events",
        json={
            "title": "Exceptional rainfall",
            "description": "Two lost days due to storm",
            "event_date": TUE,
            "event_type": "weather",
            "responsible_party": "neutral",
            "status": "notified",
            "days_claimed": 2,
            "eot_requested": 2,
            "cost_impact": 1500,
            "links": [
                {"activity_id": a["id"], "delay_days": 2, "notes": "Standing water"},
                {"activity_id": a["id"], "delay_days": 5, "notes": "Duplicate ignored"},
            ],
        },
        headers=headers,
    )
    assert event_resp.status_code == 201, event_resp.text
    event = event_resp.json()
    assert event["ref_number"] == "D-001"
    assert event["title"] == "Exceptional rainfall"
    assert event["cost_impact"] == 1500.0
    assert len(event["activities"]) == 1
    assert event["activities"][0]["activity_code"] == a["code"]
    assert event["activities"][0]["delay_days"] == 2

    dup_ref = client.post(
        f"/api/planning/projects/{pid}/delay-events",
        json={"ref_number": "D-001", "title": "Duplicate ref", "event_date": TUE},
        headers=headers,
    )
    assert dup_ref.status_code == 409
    other_project = make_project(client, headers, "PLN-C2", "Other Tower")
    other_act = add_activity(client, headers, other_project["id"], name="Other")
    bad_link = client.post(
        f"/api/planning/projects/{pid}/delay-events",
        json={
            "title": "Bad link",
            "event_date": TUE,
            "links": [{"activity_id": other_act["id"], "delay_days": 1}],
        },
        headers=headers,
    )
    assert bad_link.status_code == 400

    # Time impact analysis inserts 2 days on the critical path => 2-day slip.
    tia_resp = client.post(f"/api/planning/delay-events/{event['id']}/tia", headers=headers)
    assert tia_resp.status_code == 200, tia_resp.text
    tia = tia_resp.json()
    assert tia["base_project_finish"] == NEXT_MON
    assert tia["impacted_project_finish"] == "2026-01-14"
    assert tia["delay_days"] == 2
    assert tia["total_delay_inserted"] == 2
    assert len(tia["affected_activities"]) == 1
    changed = {row["code"]: row for row in tia["changed_activities"]}
    assert changed[a["code"]]["finish_shift_days"] == 2
    assert changed[b["code"]]["finish_shift_days"] == 2
    assert changed[c["code"]]["finish_shift_days"] == 2
    assert "analytical schedule calculation" in tia["note"]

    persisted = client.get(f"/api/planning/delay-events/{event['id']}", headers=headers).json()
    assert persisted["analysis_result"]["delay_days"] == 2
    assert persisted["analysis_result"]["impacted_project_finish"] == "2026-01-14"

    # Patch event: progress EOT status and granted days.
    patched = client.patch(
        f"/api/planning/delay-events/{event['id']}",
        json={
            "status": "assessed",
            "eot_granted": 1,
            "eot_status": "granted",
            "description": "Assessed at one day",
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "assessed"
    assert patched.json()["eot_granted"] == 1
    assert patched.json()["description"] == "Assessed at one day"

    second = client.post(
        f"/api/planning/projects/{pid}/delay-events",
        json={"title": "Late design information", "event_date": WED, "event_type": "design"},
        headers=headers,
    )
    assert second.status_code == 201
    second = second.json()
    assert second["ref_number"] == "D-002"

    listing = client.get(f"/api/planning/projects/{pid}/delay-events", headers=headers)
    assert listing.status_code == 200
    data = listing.json()
    assert data["total"] == 2
    assert data["totals"]["open_count"] == 2
    assert data["totals"]["eot_requested_total"] == 2
    assert data["totals"]["eot_granted_total"] == 1
    assert data["totals"]["cost_impact_total"] == 1500.0
    assert data["totals"]["assessed_count"] == 1

    # Current programme slips by one day; baseline comparison reflects it.
    client.patch(f"/api/planning/activities/{a['id']}", json={"duration_days": 4}, headers=headers)
    analysis_resp = client.get(f"/api/planning/projects/{pid}/delay-analysis", headers=headers)
    assert analysis_resp.status_code == 200, analysis_resp.text
    da = analysis_resp.json()
    assert da["data_date"] == MON
    assert da["summary"]["baseline_project_finish"] == NEXT_MON
    assert da["summary"]["current_project_finish"] == "2026-01-13"
    assert da["summary"]["project_finish_variance_days"] == 1
    assert len(da["current_critical_path"]) == 3
    assert da["eot_summary"] == {"requested": 2, "granted": 1, "cost_impact": 1500.0}
    assert len(da["delay_events"]) == 2
    assert da["baseline"]["id"] == baseline["id"]

    # Updating links clears the stale TIA result.
    relinked = client.patch(
        f"/api/planning/delay-events/{event['id']}",
        json={"links": [{"activity_id": b["id"], "delay_days": 1}]},
        headers=headers,
    )
    assert relinked.status_code == 200
    assert relinked.json()["analysis_result"] == {}
    assert relinked.json()["activities"][0]["activity_code"] == b["code"]

    # Delete removes links and event.
    assert (
        client.delete(f"/api/planning/delay-events/{second['id']}", headers=headers).status_code
        == 204
    )
    assert client.get(f"/api/planning/delay-events/{second['id']}", headers=headers).status_code == 404


# =========================================================================== #
# What-if and recovery scenarios
# =========================================================================== #
def test_what_if_and_recovery_scenarios(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]
    a = add_activity(client, headers, pid, name="Excavate", duration_days=3)
    b = add_activity(client, headers, pid, name="Footings", duration_days=2)
    c = add_activity(client, headers, pid, name="Backfill", duration_days=1)
    r1 = add_relationship(client, headers, pid, a["id"], b["id"])
    r2 = add_relationship(client, headers, pid, b["id"], c["id"])

    # What-if: extend A by 2 days and add 1 day lag on A->B.
    scen_resp = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={
            "name": "Severe weather window",
            "description": "Two-day excavation overrun plus lag",
            "scenario_type": "what_if",
            "base_type": "current",
            "adjustments": [
                {"kind": "activity", "activity_id": a["id"], "duration_delta": 2},
                {"kind": "relationship", "relationship_id": r1["id"], "lag_delta": 1},
            ],
        },
        headers=headers,
    )
    assert scen_resp.status_code == 201, scen_resp.text
    scen = scen_resp.json()
    assert scen["forecast_finish"] == "2026-01-15"
    assert scen["status"] == "draft"
    result = scen["result"]
    assert result["base_project_finish"] == NEXT_MON
    assert result["project_finish"] == "2026-01-15"
    assert result["delay_days"] == 3
    assert len(result["adjustments"]) == 2
    rows = {row["code"]: row for row in result["activities"]}
    assert rows[a["code"]]["scenario_duration"] == 5
    assert rows[a["code"]]["finish_variance_days"] == 2
    assert rows[c["code"]]["finish_variance_days"] == 3
    # Live programme is untouched by what-if analysis.
    assert client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()["duration_days"] == 3

    dup = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={"name": "Severe weather window", "adjustments": []},
        headers=headers,
    )
    assert dup.status_code == 409

    # Unknown activity and relationship adjustments are skipped, not fatal.
    skipped_resp = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={
            "name": "Skipped adjustments",
            "adjustments": [
                {"kind": "activity", "activity_id": "missing-id", "duration_delta": 5},
                {"kind": "relationship", "relationship_id": "missing-rel", "lag_delta": 5},
            ],
        },
        headers=headers,
    )
    assert skipped_resp.status_code == 201, skipped_resp.text
    skipped = skipped_resp.json()
    assert skipped["forecast_finish"] == NEXT_MON
    assert skipped["result"]["delay_days"] == 0
    assert all("skipped" in row for row in skipped["result"]["adjustments"])
    assert (
        client.delete(f"/api/planning/scenarios/{skipped['id']}", headers=headers).status_code == 204
    )
    assert client.get(f"/api/planning/scenarios/{skipped['id']}", headers=headers).status_code == 404

    # Editing adjustments recalculates.
    patched = client.patch(
        f"/api/planning/scenarios/{scen['id']}",
        json={
            "name": "Weather overrun revised",
            "adjustments": [{"kind": "activity", "activity_id": a["id"], "duration_delta": 1}],
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    patched_data = patched.json()
    assert patched_data["name"] == "Weather overrun revised"
    assert patched_data["forecast_finish"] == NEXT_TUE
    assert patched_data["result"]["delay_days"] == 1

    # Recovery programme based on an approved baseline accelerates work.
    baseline_resp = client.post(
        f"/api/planning/projects/{pid}/baselines", json={"name": "Contract baseline"}, headers=headers
    )
    assert baseline_resp.status_code == 201
    baseline = baseline_resp.json()
    unapproved_base_scen = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={
            "name": "Bad base",
            "scenario_type": "recovery",
            "base_type": "baseline",
            "base_baseline_id": baseline["id"],
            "adjustments": [],
        },
        headers=headers,
    )
    assert unapproved_base_scen.status_code == 400
    assert client.post(f"/api/planning/baselines/{baseline['id']}/approve", headers=headers).status_code == 200
    recovery_resp = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={
            "name": "Recovery A",
            "scenario_type": "recovery",
            "base_type": "baseline",
            "base_baseline_id": baseline["id"],
            "adjustments": [
                {"kind": "activity", "activity_id": a["id"], "duration_delta": -1}
            ],
        },
        headers=headers,
    )
    assert recovery_resp.status_code == 201, recovery_resp.text
    recovery = recovery_resp.json()
    assert recovery["forecast_finish"] == FRI
    assert recovery["result"]["delay_days"] == -1
    assert recovery["result"]["base_project_finish"] == NEXT_MON

    # Run endpoint recomputes and persists.
    live_change = client.patch(
        f"/api/planning/activities/{a['id']}", json={"duration_days": 4}, headers=headers
    )
    assert live_change.status_code == 200
    rerun = client.post(f"/api/planning/scenarios/{recovery['id']}/run", headers=headers)
    assert rerun.status_code == 200, rerun.text
    assert rerun.json()["forecast_finish"] == FRI
    current_scen = client.post(f"/api/planning/scenarios/{scen['id']}/run", headers=headers)
    assert current_scen.status_code == 200
    # Current base now has A at 4 days, plus scenario's +1 day => 5 days.
    assert current_scen.json()["result"]["base_project_finish"] == "2026-01-13"
    assert current_scen.json()["forecast_finish"] == "2026-01-14"

    # Promote applies adjustments to the live programme and recalculates.
    promoted = client.post(f"/api/planning/scenarios/{scen['id']}/promote", headers=headers)
    assert promoted.status_code == 200, promoted.text
    promo = promoted.json()
    assert promo["applied_adjustments"] == 1
    assert promo["project_finish"] == "2026-01-14"
    assert promo["scenario"]["status"] == "active"
    live_a = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    assert live_a["duration_days"] == 5
    c_live = client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()
    assert c_live["early_finish"] == "2026-01-14"

    # Promoting a scenario that only adjusts a relationship lag also works.
    rel_scen = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={
            "name": "Lag reduction",
            "adjustments": [
                {"kind": "relationship", "relationship_id": r2["id"], "lag_delta": -1}
            ],
        },
        headers=headers,
    )
    assert rel_scen.status_code == 201, rel_scen.text
    rel_scen = rel_scen.json()
    # FS -1 permits C to start the same day B finishes.
    assert rel_scen["result"]["base_project_finish"] == "2026-01-14"
    assert rel_scen["forecast_finish"] == "2026-01-13"
    rel_promoted = client.post(
        f"/api/planning/scenarios/{rel_scen['id']}/promote", headers=headers
    )
    assert rel_promoted.status_code == 200, rel_promoted.text
    assert rel_promoted.json()["applied_adjustments"] == 1
    live_c = client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()
    assert live_c["early_start"] == "2026-01-13" and live_c["early_finish"] == "2026-01-13"

    # List scenarios newest first, then delete.
    scen_list = client.get(f"/api/planning/projects/{pid}/scenarios", headers=headers).json()
    assert scen_list["total"] == 3
    assert {row["name"] for row in scen_list["items"]} == {
        "Weather overrun revised",
        "Recovery A",
        "Lag reduction",
    }
    assert client.delete(f"/api/planning/scenarios/{recovery['id']}", headers=headers).status_code == 204
    assert client.get(f"/api/planning/projects/{pid}/scenarios", headers=headers).json()["total"] == 2


# =========================================================================== #
# Reports & exports
# =========================================================================== #
def test_reports_catalog_all_formats_and_formula_safety(client):
    _, headers = register(client)
    project = make_project(client, headers, code="RPT-01")
    pid = project["id"]
    wbs = client.post(
        f"/api/planning/projects/{pid}/wbs", json={"name": "Substructure"}, headers=headers
    ).json()
    formula_act = add_activity(
        client,
        headers,
        pid,
        name="=CMD|' /C calc'!A0",
        duration_days=2,
        wbs_id=wbs["id"],
        description="<script>alert(1)</script>",
    )
    plus_act = add_activity(client, headers, pid, name="+SUM(A1:A2)", duration_days=3)
    paren_act = add_activity(
        client, headers, pid, name="Concrete (C30/37) & rebar", duration_days=1
    )
    add_relationship(client, headers, pid, formula_act["id"], plus_act["id"])
    add_relationship(client, headers, pid, plus_act["id"], paren_act["id"])
    baseline = client.post(
        f"/api/planning/projects/{pid}/baselines", json={"name": "Tender baseline"}, headers=headers
    ).json()
    assert client.post(f"/api/planning/baselines/{baseline['id']}/approve", headers=headers).status_code == 200
    res = add_resource(client, headers, pid, code="CON-01", name="Concrete gang", standard_rate=25)
    assign(client, headers, pid, formula_act["id"], res["id"], units_per_day=2)

    catalog = client.get("/api/planning/reports/catalog", headers=headers)
    assert catalog.status_code == 200
    keys = [item["key"] for item in catalog.json()["items"]]
    assert keys == [
        "master-schedule",
        "critical-path",
        "baseline-comparison",
        "resources",
        "progress",
        "lookahead-2",
        "cost-evm",
        "delay",
    ]

    for key in keys:
        for fmt, mime in (
            ("csv", "text/csv"),
            ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("pdf", "application/pdf"),
        ):
            resp = client.get(
                f"/api/planning/projects/{pid}/reports/{key}",
                params={"format": fmt},
                headers=headers,
            )
            assert resp.status_code == 200, f"{key}.{fmt}: {resp.status_code} {resp.text[:200]}"
            assert resp.headers["content-type"].startswith(mime)
            assert f".{fmt}" in resp.headers["content-disposition"]
            assert resp.headers.get("cache-control") in (None, "no-store")
            body = resp.content
            assert body
            if fmt == "csv":
                assert body.startswith(b"\xef\xbb\xbf")
                assert b"\r\n" in body
            elif fmt == "xlsx":
                with zipfile.ZipFile(io.BytesIO(body)) as zf:
                    names = set(zf.namelist())
                    assert "[Content_Types].xml" in names
                    assert "xl/workbook.xml" in names
                    assert "xl/worksheets/sheet1.xml" in names
                    sheet = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
                    assert "<worksheet" in sheet and "<sheetData>" in sheet
            else:
                assert body.startswith(b"%PDF-")
                assert b"%%EOF" in body[-32:]
                assert b"/Type /Catalog" in body

    # CSV injection is neutralised for dangerous leading characters.
    master_csv = client.get(
        f"/api/planning/projects/{pid}/reports/master-schedule",
        params={"format": "csv"},
        headers=headers,
    )
    rows = list(csv.reader(io.StringIO(master_csv.content.decode("utf-8-sig"))))
    header = rows[0]
    assert "Activity Name" in header
    name_idx = header.index("Activity Name")
    names = [row[name_idx] for row in rows[1:]]
    assert "'=CMD|' /C calc'!A0" in names or any("'=CMD" in n for n in names if n.startswith("'="))
    assert "'+SUM(A1:A2)" in names
    # Raw CSV must not begin any field with an unescaped formula trigger.
    for row in rows[1:]:
        for cell in row:
            assert not cell.startswith(("=", "+", "@"))

    # XLSX escaping and formula neutralisation.
    master_xlsx = client.get(
        f"/api/planning/projects/{pid}/reports/master-schedule",
        params={"format": "xlsx"},
        headers=headers,
    )
    with zipfile.ZipFile(io.BytesIO(master_xlsx.content)) as zf:
        sheet = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "`" not in sheet  # sanity: no raw backtick placeholders
    assert "<t xml:space=\"preserve\">'=CMD|' /C calc'!A0</t>" in sheet
    assert "<t xml:space=\"preserve\">'+SUM(A1:A2)</t>" in sheet
    assert "Concrete (C30/37) &amp; rebar" in sheet

    # Key report content: baseline comparison references approved baseline.
    baseline_csv = client.get(
        f"/api/planning/projects/{pid}/reports/baseline-comparison",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    assert formula_act["code"] in baseline_csv
    assert "Baseline Start,Baseline Finish" in baseline_csv
    baseline_rows = list(csv.reader(io.StringIO(baseline_csv)))
    b_head = baseline_rows[0]
    b_row = next(r for r in baseline_rows[1:] if r[b_head.index("Activity ID")] == plus_act["code"])
    # Status is the live activity status; Change is the comparison classification.
    assert b_row[b_head.index("Status")] == "not_started"
    assert b_row[b_head.index("Change")] == "unchanged"

    # Lookahead and resource reports include rows.
    res_csv = client.get(
        f"/api/planning/projects/{pid}/reports/resources",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    assert "Concrete gang" in res_csv and formula_act["code"] in res_csv
    crit_csv = client.get(
        f"/api/planning/projects/{pid}/reports/critical-path",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    assert formula_act["code"] in crit_csv
    crit_rows = list(csv.reader(io.StringIO(crit_csv)))
    c_head = crit_rows[0]
    driving_idx = c_head.index("Driving Predecessors")
    by_code = {r[c_head.index("Activity ID")]: r for r in crit_rows[1:]}
    assert by_code[plus_act["code"]][driving_idx] == f"{formula_act['code']} FS"
    assert by_code[formula_act["code"]][driving_idx] == ""
    progress_csv = client.get(
        f"/api/planning/projects/{pid}/reports/progress",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    assert plus_act["code"] in progress_csv
    delay_csv = client.get(
        f"/api/planning/projects/{pid}/reports/delay",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    assert "Ref,Title" in delay_csv
    evm_csv = client.get(
        f"/api/planning/projects/{pid}/reports/cost-evm",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    assert "TOTAL" in evm_csv and "EAC" in evm_csv
    lookahead_csv = client.get(
        f"/api/planning/projects/{pid}/reports/lookahead-2",
        params={"format": "csv"},
        headers=headers,
    ).content.decode("utf-8-sig")
    # WBS is \"1\" (Substructure) and activities appear when within the 2-week window.
    assert "Activity ID" in lookahead_csv

    # Unknown report, invalid format, and missing project.
    assert (
        client.get(
            f"/api/planning/projects/{pid}/reports/unknown", params={"format": "csv"}, headers=headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/planning/projects/{pid}/reports/master-schedule",
            params={"format": "xml"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/planning/projects/does-not-exist/reports/master-schedule",
            params={"format": "csv"},
            headers=headers,
        ).status_code
        == 404
    )


# =========================================================================== #
# XER and MS Project XML export/import
# =========================================================================== #
def _seed_programme(client, headers, code="IMPT-01"):
    project = make_project(client, headers, code=code, name="Import Source Tower")
    pid = project["id"]
    root = client.post(
        f"/api/planning/projects/{pid}/wbs", json={"name": "Substructure"}, headers=headers
    ).json()
    child = client.post(
        f"/api/planning/projects/{pid}/wbs",
        json={"name": "Foundations", "parent_id": root["id"]},
        headers=headers,
    ).json()
    a = add_activity(
        client, headers, pid, name="Excavate & clear", code="A100", duration_days=3, wbs_id=root["id"]
    )
    b = add_activity(
        client,
        headers,
        pid,
        name="Footings",
        code="B200",
        duration_days=2,
        wbs_id=child["id"],
        constraint_type="SNET",
        constraint_date=NEXT_MON,
    )
    milestone = add_activity(
        client,
        headers,
        pid,
        name="Substructure handover",
        code="M300",
        activity_type="milestone",
        wbs_id=child["id"],
    )
    done = add_activity(client, headers, pid, name="Site setup", code="X050", duration_days=1)
    client.patch(
        f"/api/planning/activities/{done['id']}",
        json={"status": "completed", "actual_start": MON, "actual_finish": MON},
        headers=headers,
    )
    rel = add_relationship(client, headers, pid, a["id"], b["id"], rel_type="FS", lag_days=1)
    add_relationship(client, headers, pid, b["id"], milestone["id"], rel_type="FS", lag_days=0)
    scheduled = {
        act["code"]: client.get(f"/api/planning/activities/{act['id']}", headers=headers).json()
        for act in (a, b, milestone, done)
    }
    return {
        "project": project,
        "pid": pid,
        "wbs": [root, child],
        "activities": {"A100": a, "B200": b, "M300": milestone, "X050": done},
        "scheduled": scheduled,
        "relationship": rel,
    }


def _act_map(client, headers, project_id):
    resp = client.get(
        f"/api/planning/projects/{project_id}/activities", params={"page_size": 100}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return {row["code"]: row for row in resp.json()["items"]}


def test_xer_export_import_roundtrip_and_errors(client):
    _, headers = register(client)
    src = _seed_programme(client, headers)
    pid = src["pid"]
    # B: SNET Mon 12 Jan 2d finishes Tue 13 Jan; M follows Wed 14 Jan.
    assert src["scheduled"]["A100"]["early_finish"] == WED
    assert src["scheduled"]["B200"]["early_start"] == NEXT_MON
    assert src["scheduled"]["B200"]["early_finish"] == NEXT_TUE
    assert src["scheduled"]["M300"]["early_start"] == NEXT_WED

    export = client.get(f"/api/planning/projects/{pid}/export/xer", headers=headers)
    assert export.status_code == 200, export.text
    assert export.headers["content-type"].startswith("text/plain")
    assert "IMPT-01_buildpilot.xer" in export.headers["content-disposition"]
    xer = export.content.decode("utf-8")
    assert xer.startswith("ERMHDR")
    assert "%T\tPROJECT" in xer and "%T\tCALENDAR" in xer and "%T\tTASK" in xer and "%T\tTASKPRED" in xer
    assert "A100" in xer and "Excavate & clear" in xer and "TT_Mile" in xer
    assert "CS_SNET" in xer and "PR_FS" in xer and "\t8\n" in xer.replace("\r\n", "\n")
    assert "Substructure" in xer and "Foundations" in xer
    assert "TK_Complete" in xer

    # Import into fresh project replacing its (empty) programme.
    target = make_project(client, headers, code="IMPT-02", name="XER Import Target")
    tid = target["id"]
    imp = client.post(
        f"/api/planning/projects/{tid}/import/xer",
        params={"replace": True},
        files={"file": ("programme.xer", export.content, "text/plain")},
        headers=headers,
    )
    assert imp.status_code == 200, imp.text
    summary = imp.json()
    assert summary["activities"] == 4
    assert summary["relationships"] == 2
    assert summary["wbs_nodes"] == 2
    assert summary["project_finish"] == src["scheduled"]["M300"]["early_finish"]
    assert isinstance(summary["warnings"], list)

    imported = _act_map(client, headers, tid)
    assert set(imported) == {"A100", "B200", "M300", "X050"}
    assert imported["A100"]["name"] == "Excavate & clear"
    assert imported["A100"]["duration_days"] == 3
    assert imported["A100"]["wbs_name"] == "Substructure"
    assert imported["B200"]["wbs_name"] == "Foundations"
    assert imported["B200"]["wbs_code"] == "1.1"
    assert imported["B200"]["constraint_type"] == "SNET"
    assert imported["B200"]["constraint_date"] == NEXT_MON
    assert imported["B200"]["early_start"] == NEXT_MON
    assert imported["B200"]["early_finish"] == NEXT_TUE
    assert imported["M300"]["activity_type"] == "milestone"
    assert imported["M300"]["duration_days"] == 0
    assert imported["M300"]["early_start"] == NEXT_WED
    assert imported["X050"]["status"] == "completed"
    assert imported["X050"]["percent_complete"] == 100.0
    assert imported["X050"]["actual_start"] == MON and imported["X050"]["actual_finish"] == MON
    rels = client.get(f"/api/planning/projects/{tid}/relationships", headers=headers).json()
    assert rels["total"] == 2
    rel_a_b = next(r for r in rels["items"] if r["predecessor_code"] == "A100")
    assert rel_a_b["rel_type"] == "FS" and rel_a_b["lag_days"] == 1
    for code in ("A100", "B200", "M300", "X050"):
        assert imported[code]["early_start"] == src["scheduled"][code]["early_start"]
        assert imported[code]["early_finish"] == src["scheduled"][code]["early_finish"]

    # Importing again without replace merges and de-duplicates codes.
    third = make_project(client, headers, code="IMPT-03", name="XER Merge Target")
    third_id = third["id"]
    add_activity(client, headers, third_id, code="A100", name="Existing activity", duration_days=1)
    merge = client.post(
        f"/api/planning/projects/{third_id}/import/xer",
        files={"file": ("programme.xer", export.content, "text/plain")},
        headers=headers,
    )
    assert merge.status_code == 200, merge.text
    merge_data = merge.json()
    assert merge_data["activities"] == 4
    assert "A100" in merge_data["skipped_codes"]
    merged = _act_map(client, headers, third_id)
    assert len(merged) == 5
    assert merged["A100"]["name"] == "Existing activity"
    assert merged["A100-2"]["name"] == "Excavate & clear"

    # Replacing on a populated project clears old planning data first.
    client.post(
        f"/api/planning/projects/{third_id}/import/xer",
        params={"replace": True},
        files={"file": ("programme.xer", export.content, "text/plain")},
        headers=headers,
    )
    replaced = _act_map(client, headers, third_id)
    assert len(replaced) == 4
    assert "A100-2" not in replaced
    assert replaced["A100"]["name"] == "Excavate & clear"

    # Invalid uploads.
    bad = client.post(
        f"/api/planning/projects/{tid}/import/xer",
        files={"file": ("empty.xer", b"ERMHDR\t19.12\n%E\n", "text/plain")},
        headers=headers,
    )
    assert bad.status_code == 400
    assert "TASK" in bad.json()["detail"]


def test_mspdi_export_import_roundtrip_and_errors(client):
    _, headers = register(client)
    src = _seed_programme(client, headers, code="MSP-01")
    pid = src["pid"]

    export = client.get(f"/api/planning/projects/{pid}/export/mspdi", headers=headers)
    assert export.status_code == 200, export.text
    assert export.headers["content-type"].startswith("application/xml")
    assert "MSP-01_buildpilot.xml" in export.headers["content-disposition"]
    xml_text = export.content.decode("utf-8")
    root = ET.fromstring(export.content)
    ns = {"p": "http://schemas.microsoft.com/project"}
    tasks = root.findall("./p:Tasks/p:Task", ns)
    # UID 0 summary task plus four activities.
    assert len(tasks) == 5
    by_name = {t.findtext("p:Name", namespaces=ns): t for t in tasks}
    assert "Excavate & clear" in by_name and "Footings" in by_name and "Substructure handover" in by_name
    foot = by_name["Footings"]
    assert foot.findtext("p:Duration", namespaces=ns) == "PT16H0M0S"
    assert foot.findtext("p:ConstraintType", namespaces=ns) == "4"
    assert foot.findtext("p:ConstraintDate", namespaces=ns) == "2026-01-12T08:00:00"
    assert foot.findtext("p:WBS", namespaces=ns) == "1.1"
    handover = by_name["Substructure handover"]
    assert handover.findtext("p:Milestone", namespaces=ns) == "1"
    assert handover.findtext("p:Duration", namespaces=ns) == "PT0H0M0S"
    links = foot.findall("p:PredecessorLink", ns)
    assert len(links) == 1
    assert links[0].findtext("p:Type", namespaces=ns) == "1"
    assert links[0].findtext("p:LinkLag", namespaces=ns) == "4800"
    assert by_name["Site setup"].findtext("p:PercentComplete", namespaces=ns) == "100"
    assert by_name["Excavate & clear"].findtext("p:ConstraintType", namespaces=ns) == "0"

    # Import into fresh project.
    target = make_project(client, headers, code="MSP-02", name="MSPDI Import Target")
    tid = target["id"]
    imp = client.post(
        f"/api/planning/projects/{tid}/import/mspdi",
        params={"replace": True},
        files={"file": ("programme.xml", export.content, "application/xml")},
        headers=headers,
    )
    assert imp.status_code == 200, imp.text
    summary = imp.json()
    assert summary["activities"] == 4
    assert summary["relationships"] == 2
    assert summary["wbs_nodes"] == 2
    assert summary["project_finish"] == src["scheduled"]["M300"]["early_finish"]

    imported = _act_map(client, headers, tid)
    by_name_imported = {row["name"]: row for row in imported.values()}
    assert set(by_name_imported) == {
        "Excavate & clear",
        "Footings",
        "Substructure handover",
        "Site setup",
    }
    ea = by_name_imported["Excavate & clear"]
    foot = by_name_imported["Footings"]
    handover = by_name_imported["Substructure handover"]
    done = by_name_imported["Site setup"]
    # Unconstrained tasks stay unconstrained (ASAP), not ALAP.
    assert ea["constraint_type"] is None
    assert ea["duration_days"] == 3
    assert foot["constraint_type"] == "SNET"
    assert foot["constraint_date"] == NEXT_MON
    assert foot["early_start"] == NEXT_MON and foot["early_finish"] == NEXT_TUE
    assert handover["activity_type"] == "milestone" and handover["duration_days"] == 0
    assert handover["early_start"] == NEXT_WED
    assert done["status"] == "completed" and done["percent_complete"] == 100.0
    assert done["actual_start"] == MON and done["actual_finish"] == MON
    assert ea["early_start"] == MON and ea["early_finish"] == WED
    source_by_name = {row["name"]: row for row in src["scheduled"].values()}
    for name, row in by_name_imported.items():
        assert row["early_start"] == source_by_name[name]["early_start"]
        assert row["early_finish"] == source_by_name[name]["early_finish"]
    rels = client.get(f"/api/planning/projects/{tid}/relationships", headers=headers).json()
    assert rels["total"] == 2
    rel_a_b = next(r for r in rels["items"] if r["predecessor_code"] == ea["code"])
    assert rel_a_b["successor_code"] == foot["code"]
    assert rel_a_b["rel_type"] == "FS" and rel_a_b["lag_days"] == 1

    # Invalid MS Project XML payloads.
    bad_xml = client.post(
        f"/api/planning/projects/{tid}/import/mspdi",
        files={"file": ("bad.xml", b"<Project><Tasks>", "application/xml")},
        headers=headers,
    )
    assert bad_xml.status_code == 400
    no_tasks = client.post(
        f"/api/planning/projects/{tid}/import/mspdi",
        files={"file": ("no-tasks.xml", b'<?xml version="1.0"?><Project></Project>', "application/xml")},
        headers=headers,
    )
    assert no_tasks.status_code == 400
    empty_tasks = client.post(
        f"/api/planning/projects/{tid}/import/mspdi",
        files={
            "file": (
                "empty.xml",
                b'<?xml version="1.0"?><Project xmlns="http://schemas.microsoft.com/project"><Tasks></Tasks></Project>',
                "application/xml",
            )
        },
        headers=headers,
    )
    assert empty_tasks.status_code == 400

    # Constraint mapping preserves all supported constraint types.
    a = src["activities"]["A100"]
    for ctype in ("SNET", "SNLT", "FNET", "FNLT", "MSO", "MFO"):
        patched = client.patch(
            f"/api/planning/activities/{a['id']}",
            json={"constraint_type": ctype, "constraint_date": "2026-01-08"},
            headers=headers,
        )
        assert patched.status_code == 200, patched.text
        check = client.get(f"/api/planning/projects/{pid}/export/mspdi", headers=headers).content
        check_root = ET.fromstring(check)
        check_tasks = check_root.findall("./p:Tasks/p:Task", ns)
        target_task = next(
            t for t in check_tasks if t.findtext("p:Name", namespaces=ns) == "Excavate & clear"
        )
        expected_num = {"MSO": "2", "MFO": "3", "SNET": "4", "SNLT": "5", "FNET": "6", "FNLT": "7"}[ctype]
        assert target_task.findtext("p:ConstraintType", namespaces=ns) == expected_num
        assert target_task.findtext("p:ConstraintDate", namespaces=ns) == "2026-01-08T08:00:00"
        # XER export also carries the constraint code.
        xer_check = client.get(f"/api/planning/projects/{pid}/export/xer", headers=headers).content.decode()
        assert f"CS_{ctype}" in xer_check
