from __future__ import annotations

from datetime import date

from tests.conftest import create_budget, invite_and_accept, register

MON = "2026-01-05"
TUE = "2026-01-06"
WED = "2026-01-07"
THU = "2026-01-08"
FRI = "2026-01-09"
NEXT_MON = "2026-01-12"
NEXT_TUE = "2026-01-13"
NEXT_WED = "2026-01-14"


def make_project(client, headers, code="PLN-001", name="Planning Tower"):
    response = client.post(
        "/api/projects",
        json={
            "name": name,
            "code": code,
            "description": "Planning test project",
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


def patch_activity(client, headers, activity_id, **changes):
    response = client.patch(f"/api/planning/activities/{activity_id}", json=changes, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# =========================================================================== #
# Setup, calendars, settings
# =========================================================================== #
def test_planning_setup_is_lazy_and_idempotent(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    settings = client.get(f"/api/planning/projects/{pid}/settings", headers=headers)
    assert settings.status_code == 200, settings.text
    data = settings.json()
    assert data["schedule_start"] == MON
    assert data["data_date"] == MON
    assert data["must_finish_date"] == "2026-06-30"
    assert data["critical_float_threshold"] == 0
    assert data["near_critical_days"] == 5
    assert data["default_calendar_id"]

    cals = client.get(f"/api/planning/projects/{pid}/calendars", headers=headers).json()
    assert cals["total"] == 1
    cal = cals["items"][0]
    assert cal["is_default"] is True
    assert cal["workweek"] == [0, 1, 2, 3, 4]
    assert cal["hours_per_day"] == 8.0
    assert cal["exceptions"] == []
    assert cal["activity_count"] == 0

    # Repeated reads do not create duplicate settings or calendars.
    again = client.get(f"/api/planning/projects/{pid}/calendars", headers=headers).json()
    assert again["total"] == 1
    runs = client.get(f"/api/planning/projects/{pid}/schedule/runs", headers=headers).json()
    assert runs["total"] == 0


def test_calendar_crud_default_switching_and_validation(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    bad = client.post(
        f"/api/planning/projects/{pid}/calendars",
        json={"name": "Bad", "workweek": [7]},
        headers=headers,
    )
    assert bad.status_code == 400
    dup_exc = client.post(
        f"/api/planning/projects/{pid}/calendars",
        json={
            "name": "Dup exception",
            "exceptions": [
                {"exception_date": WED, "name": "Holiday"},
                {"exception_date": WED, "name": "Holiday again"},
            ],
        },
        headers=headers,
    )
    assert dup_exc.status_code == 400

    created = client.post(
        f"/api/planning/projects/{pid}/calendars",
        json={
            "name": "6-day site calendar",
            "description": "Includes Saturdays",
            "workweek": [0, 1, 2, 3, 4, 5],
            "hours_per_day": 9,
            "exceptions": [
                {"exception_date": "2026-01-07", "name": "Site closed", "is_working": False}
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    cal = created.json()
    assert cal["workweek"] == [0, 1, 2, 3, 4, 5]
    assert len(cal["exceptions"]) == 1
    assert cal["exceptions"][0]["name"] == "Site closed"

    dup_name = client.post(
        f"/api/planning/projects/{pid}/calendars",
        json={"name": "6-day site calendar"},
        headers=headers,
    )
    assert dup_name.status_code == 409

    patched = client.patch(
        f"/api/planning/calendars/{cal['id']}",
        json={
            "name": "6-day calendar",
            "hours_per_day": 10,
            "exceptions": [
                {"exception_date": "2026-01-07", "name": "Site closed", "is_working": False},
                {"exception_date": "2026-01-10", "name": "Weekend shift", "is_working": True},
            ],
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["hours_per_day"] == 10
    assert len(patched.json()["exceptions"]) == 2

    # Switching the default calendar updates project settings.
    made_default = client.patch(
        f"/api/planning/calendars/{cal['id']}", json={"is_default": True}, headers=headers
    )
    assert made_default.status_code == 200, made_default.text
    settings = client.get(f"/api/planning/projects/{pid}/settings", headers=headers).json()
    assert settings["default_calendar_id"] == cal["id"]
    cals = client.get(f"/api/planning/projects/{pid}/calendars", headers=headers).json()
    defaults = [c for c in cals["items"] if c["is_default"]]
    assert len(defaults) == 1 and defaults[0]["id"] == cal["id"]

    # The default calendar cannot be deleted.
    assert client.delete(f"/api/planning/calendars/{cal['id']}", headers=headers).status_code == 400
    # Non-default calendar can be deleted.
    fallback = [c for c in cals["items"] if not c["is_default"]][0]
    deleted = client.delete(f"/api/planning/calendars/{fallback['id']}", headers=headers)
    assert deleted.status_code == 204

    # Settings update validates ordering and updates must-finish.
    bad_settings = client.patch(
        f"/api/planning/projects/{pid}/settings",
        json={"data_date": "2025-12-01"},
        headers=headers,
    )
    assert bad_settings.status_code == 400
    good = client.patch(
        f"/api/planning/projects/{pid}/settings",
        json={
            "data_date": FRI,
            "must_finish_date": "2026-03-31",
            "critical_float_threshold": 1,
            "near_critical_days": 3,
        },
        headers=headers,
    )
    assert good.status_code == 200, good.text
    assert good.json()["data_date"] == FRI
    assert good.json()["must_finish_date"] == "2026-03-31"
    assert good.json()["near_critical_days"] == 3

    # Setting the default via settings also works.
    settings_patch = client.patch(
        f"/api/planning/projects/{pid}/settings",
        json={"default_calendar_id": cal["id"]},
        headers=headers,
    )
    assert settings_patch.status_code == 200


def test_calendar_holidays_affect_schedule(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]
    cals = client.get(f"/api/planning/projects/{pid}/calendars", headers=headers).json()
    default_id = cals["items"][0]["id"]

    a = add_activity(client, headers, pid, name="Five day task", duration_days=5)
    assert a["early_finish"] == FRI

    patched = client.patch(
        f"/api/planning/calendars/{default_id}",
        json={"exceptions": [{"exception_date": WED, "name": "Holiday", "is_working": False}]},
        headers=headers,
    )
    assert patched.status_code == 200
    refreshed = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    # Skipping Wednesday pushes a 5-day task finishing Monday.
    assert refreshed["early_finish"] == NEXT_MON


# =========================================================================== #
# WBS & activity codes
# =========================================================================== #
def test_wbs_hierarchy_codes_and_guards(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    root = client.post(
        f"/api/planning/projects/{pid}/wbs", json={"name": "Enabling Works"}, headers=headers
    )
    assert root.status_code == 201, root.text
    root = root.json()
    assert root["code"] == "1"

    child = client.post(
        f"/api/planning/projects/{pid}/wbs",
        json={"name": "Site clearance", "parent_id": root["id"]},
        headers=headers,
    ).json()
    assert child["code"] == "1.1"

    sibling = client.post(
        f"/api/planning/projects/{pid}/wbs",
        json={"name": "Temporary works", "parent_id": root["id"]},
        headers=headers,
    ).json()
    assert sibling["code"] == "1.2"

    second_root = client.post(
        f"/api/planning/projects/{pid}/wbs", json={"name": "Substructure"}, headers=headers
    ).json()
    assert second_root["code"] == "2"

    dup = client.post(
        f"/api/planning/projects/{pid}/wbs",
        json={"name": "Duplicate", "code": "1"},
        headers=headers,
    )
    assert dup.status_code == 409

    # A node cannot be moved under itself or a descendant.
    cycle = client.patch(
        f"/api/planning/wbs/{root['id']}", json={"parent_id": child["id"]}, headers=headers
    )
    assert cycle.status_code == 400

    rename = client.patch(
        f"/api/planning/wbs/{child['id']}",
        json={"name": "Cleared site", "description": "Strip and clear"},
        headers=headers,
    )
    assert rename.status_code == 200
    assert rename.json()["name"] == "Cleared site"

    act = add_activity(client, headers, pid, name="Clear site", duration_days=2, wbs_id=child["id"])
    assert act["wbs_code"] == "1.1"

    listing = client.get(f"/api/planning/projects/{pid}/wbs", headers=headers).json()
    assert len(listing["items"]) == 4
    assert len(listing["tree"]) == 2
    tree_root = next(n for n in listing["tree"] if n["id"] == root["id"])
    assert len(tree_root["children"]) == 2
    assert tree_root["total_activity_count"] == 1
    assert tree_root["children"][0]["activity_count"] == 1

    # Cannot delete a WBS node with children or activities.
    assert client.delete(f"/api/planning/wbs/{root['id']}", headers=headers).status_code == 400
    assert client.delete(f"/api/planning/wbs/{child['id']}", headers=headers).status_code == 400

    # Move activity out, remove children, then delete.
    patch_activity(client, headers, act["id"], wbs_id=None)
    assert client.delete(f"/api/planning/wbs/{child['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/planning/wbs/{sibling['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/planning/wbs/{root['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/planning/wbs/{second_root['id']}", headers=headers).status_code == 204


def test_activity_code_types_values_and_assignment(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    type_resp = client.post(
        f"/api/planning/projects/{pid}/activity-codes/types",
        json={"name": "Discipline", "description": "Trade discipline"},
        headers=headers,
    )
    assert type_resp.status_code == 201, type_resp.text
    ctype = type_resp.json()
    dup = client.post(
        f"/api/planning/projects/{pid}/activity-codes/types",
        json={"name": "Discipline"},
        headers=headers,
    )
    assert dup.status_code == 409

    civil = client.post(
        f"/api/planning/activity-codes/types/{ctype['id']}/values",
        json={"value": "Civil", "color": "#2563eb", "sort_order": 1},
        headers=headers,
    )
    assert civil.status_code == 201, civil.text
    civil = civil.json()
    mep = client.post(
        f"/api/planning/activity-codes/types/{ctype['id']}/values",
        json={"value": "MEP", "color": "#0f766e", "sort_order": 2},
        headers=headers,
    ).json()
    dup_value = client.post(
        f"/api/planning/activity-codes/types/{ctype['id']}/values",
        json={"value": "Civil"},
        headers=headers,
    )
    assert dup_value.status_code == 409

    renamed = client.patch(
        f"/api/planning/activity-codes/values/{civil['id']}",
        json={"description": "Civil works"},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["description"] == "Civil works"

    act = add_activity(client, headers, pid, name="Pour slab", code_value_ids=[civil["id"]])
    assert len(act["code_values"]) == 1
    assert act["code_values"][0]["type_name"] == "Discipline"
    assert act["code_values"][0]["value"] == "Civil"

    swapped = patch_activity(client, headers, act["id"], code_value_ids=[mep["id"]])
    assert [c["value"] for c in swapped["code_values"]] == ["MEP"]

    listed = client.get(f"/api/planning/projects/{pid}/activity-codes", headers=headers).json()
    assert listed["total"] == 1
    assert len(listed["items"][0]["values"]) == 2

    deleted = client.delete(
        f"/api/planning/activity-codes/values/{mep['id']}", headers=headers
    )
    assert deleted.status_code == 204
    after = client.get(f"/api/planning/activities/{act['id']}", headers=headers).json()
    assert after["code_values"] == []

    # Deleting a code type cascades its values.
    assert (
        client.delete(f"/api/planning/activity-codes/types/{ctype['id']}", headers=headers).status_code
        == 204
    )
    assert client.get(f"/api/planning/projects/{pid}/activity-codes", headers=headers).json()["total"] == 0


# =========================================================================== #
# Activities, relationships, scheduling, critical path, gantt, overview
# =========================================================================== #
def test_activity_and_relationship_scheduling_lifecycle(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]

    a = add_activity(client, headers, pid, name="Excavate", duration_days=3)
    assert a["code"] == "A0001"
    assert a["early_start"] == MON and a["early_finish"] == WED
    assert a["is_critical"] is True

    b = add_activity(client, headers, pid, name="Footings", duration_days=2)
    assert b["code"] == "A0002"
    assert b["early_start"] == MON and b["early_finish"] == TUE

    c = add_activity(client, headers, pid, name="Substructure complete", activity_type="milestone")
    assert c["code"] == "A0003"
    assert c["duration_days"] == 0
    assert c["early_start"] == MON and c["early_finish"] == MON

    dup_code = client.post(
        f"/api/planning/projects/{pid}/activities",
        json={"name": "Dup", "code": "A0001"},
        headers=headers,
    )
    assert dup_code.status_code == 409
    bad_constraint = client.post(
        f"/api/planning/projects/{pid}/activities",
        json={"name": "Bad constraint", "constraint_type": "SNET"},
        headers=headers,
    )
    assert bad_constraint.status_code == 400

    r1 = add_relationship(client, headers, pid, a["id"], b["id"])
    assert r1["predecessor_code"] == "A0001"
    b_after = client.get(f"/api/planning/activities/{b['id']}", headers=headers).json()
    assert b_after["early_start"] == THU and b_after["early_finish"] == FRI

    r2 = add_relationship(client, headers, pid, b["id"], c["id"])
    c_after = client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()
    assert c_after["early_start"] == NEXT_MON and c_after["early_finish"] == NEXT_MON

    # Duplicate, self and circular logic are rejected.
    dup_rel = client.post(
        f"/api/planning/projects/{pid}/relationships",
        json={"predecessor_id": a["id"], "successor_id": b["id"]},
        headers=headers,
    )
    assert dup_rel.status_code == 409
    self_rel = client.post(
        f"/api/planning/projects/{pid}/relationships",
        json={"predecessor_id": a["id"], "successor_id": a["id"]},
        headers=headers,
    )
    assert self_rel.status_code == 400
    cycle = client.post(
        f"/api/planning/projects/{pid}/relationships",
        json={"predecessor_id": c["id"], "successor_id": a["id"]},
        headers=headers,
    )
    assert cycle.status_code == 400
    assert "Circular" in cycle.json()["detail"]

    # Updating lag recalculates the schedule.
    lagged = client.patch(
        f"/api/planning/relationships/{r2['id']}", json={"lag_days": 2}, headers=headers
    )
    assert lagged.status_code == 200, lagged.text
    c_lag = client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()
    assert c_lag["early_start"] == NEXT_WED

    # Relationship type SS with lag 1 pulls B's start forward.
    ss = client.patch(
        f"/api/planning/relationships/{r1['id']}",
        json={"rel_type": "SS", "lag_days": 1},
        headers=headers,
    )
    assert ss.status_code == 200
    b_ss = client.get(f"/api/planning/activities/{b['id']}", headers=headers).json()
    assert b_ss["early_start"] == TUE

    # Restore FS zero lag.
    client.patch(
        f"/api/planning/relationships/{r1['id']}",
        json={"rel_type": "FS", "lag_days": 0},
        headers=headers,
    )
    client.patch(f"/api/planning/relationships/{r2['id']}", json={"lag_days": 0}, headers=headers)

    # Constraints via PATCH.
    constrained = patch_activity(
        client, headers, a["id"], constraint_type="SNET", constraint_date=WED
    )
    assert constrained["early_start"] == WED
    assert constrained["early_finish"] == FRI
    c_constrained = client.get(f"/api/planning/activities/{c['id']}", headers=headers).json()
    # A runs Wed-Fri, B Mon-Tue, so the milestone lands on Wednesday next week.
    assert c_constrained["early_start"] == NEXT_WED
    invalid_patch = client.patch(
        f"/api/planning/activities/{b['id']}",
        json={"constraint_type": "SNET"},
        headers=headers,
    )
    assert invalid_patch.status_code == 400
    cleared = patch_activity(client, headers, a["id"], constraint_type=None)
    assert cleared["constraint_type"] is None and cleared["constraint_date"] is None

    # Marking activity complete locks actuals and drives successors.
    completed = patch_activity(
        client,
        headers,
        a["id"],
        status="completed",
        actual_start=MON,
        actual_finish=TUE,
    )
    assert completed["percent_complete"] == 100.0
    assert completed["remaining_duration"] == 0
    assert completed["early_finish"] == TUE
    b_done = client.get(f"/api/planning/activities/{b['id']}", headers=headers).json()
    assert b_done["early_start"] == WED
    assert b_done["early_finish"] == THU

    # Bulk update.
    bulk = client.post(
        f"/api/planning/projects/{pid}/activities/bulk",
        json={"activity_ids": [b["id"], c["id"]], "priority": 50},
        headers=headers,
    )
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()["updated"] == 2
    assert all(item["priority"] == 50 for item in bulk.json()["items"])

    # Critical path endpoint.
    cp = client.get(f"/api/planning/projects/{pid}/critical-path", headers=headers).json()
    assert cp["summary"]["critical_count"] == len(cp["items"])
    assert len(cp["items"]) >= 2
    assert cp["items"][0]["status"] != "completed"
    assert any(rel["is_driving"] for rel in cp["driving_relationships"])
    assert cp["summary"]["project_finish"] == FRI
    assert any(a_item["id"] == a["id"] for a_item in cp["all_activities"])

    # Manual schedule run and run history.
    run = client.post(f"/api/planning/projects/{pid}/schedule", headers=headers)
    assert run.status_code == 200, run.text
    run_data = run.json()
    assert run_data["project_finish"] == FRI
    assert run_data["run"]["trigger"] == "manual"
    assert run_data["settings"]["schedule_revision"] >= 2
    runs = client.get(f"/api/planning/projects/{pid}/schedule/runs", headers=headers).json()
    assert runs["total"] >= 1
    assert runs["items"][0]["trigger"] == "manual"

    # Gantt payload bundles activities, relationships, settings, baseline info and warnings.
    gantt = client.get(f"/api/planning/projects/{pid}/gantt", headers=headers).json()
    assert gantt["project"]["id"] == pid
    assert len(gantt["activities"]) == 3
    assert len(gantt["relationships"]) == 2
    assert gantt["settings"]["default_calendar_id"]
    assert gantt["baseline"] is None
    assert gantt["baseline_activities"] == []
    assert isinstance(gantt["warnings"], list)
    assert gantt["activities"][0]["predecessor_count"] + gantt["activities"][0]["successor_count"] >= 0

    # Filtering and search.
    filtered = client.get(
        f"/api/planning/projects/{pid}/activities",
        params={"status": "in_progress"},
        headers=headers,
    ).json()
    assert filtered["total"] == 0
    search = client.get(
        f"/api/planning/projects/{pid}/activities",
        params={"search": "Foot"},
        headers=headers,
    ).json()
    assert search["total"] == 1 and search["items"][0]["name"] == "Footings"
    critical_only = client.get(
        f"/api/planning/projects/{pid}/activities",
        params={"critical": True},
        headers=headers,
    ).json()
    assert critical_only["total"] >= 1

    # Overview dashboard payload.
    overview = client.get(f"/api/planning/projects/{pid}/overview", headers=headers).json()
    metrics = overview["metrics"]
    assert metrics["activity_count"] == 3
    assert metrics["task_count"] == 2 and metrics["milestone_count"] == 1
    assert metrics["relationship_count"] == 2
    assert metrics["completed_count"] == 1
    assert metrics["baseline_count"] == 0
    assert metrics["data_date"] if "data_date" in metrics else True
    assert "evm" in overview and "lookahead" in overview
    assert overview["project"]["id"] == pid
    assert len(overview["recent_runs"]) >= 1

    portfolio = client.get("/api/planning/overview", headers=headers).json()
    assert portfolio["total"] == 1
    assert portfolio["items"][0]["project_id"] == pid
    assert portfolio["items"][0]["activity_count"] == 3

    # Delete relationship then activity; cascade cleans up logic.
    assert client.delete(f"/api/planning/relationships/{r2['id']}", headers=headers).status_code == 204
    rels = client.get(f"/api/planning/projects/{pid}/relationships", headers=headers).json()
    assert rels["total"] == 1
    assert client.delete(f"/api/planning/activities/{b['id']}", headers=headers).status_code == 204
    rels = client.get(f"/api/planning/projects/{pid}/relationships", headers=headers).json()
    assert rels["total"] == 0
    remaining = client.get(f"/api/planning/projects/{pid}/activities", headers=headers).json()
    assert remaining["total"] == 2
    assert client.get(f"/api/planning/activities/{b['id']}", headers=headers).status_code == 404


def test_duration_and_progress_patch_recalculates(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]
    a = add_activity(client, headers, pid, name="A", duration_days=2)
    b = add_activity(client, headers, pid, name="B", duration_days=2)
    add_relationship(client, headers, pid, a["id"], b["id"])

    b2 = patch_activity(client, headers, a["id"], duration_days=5)
    assert b2["early_finish"] == FRI
    b_after = client.get(f"/api/planning/activities/{b['id']}", headers=headers).json()
    assert b_after["early_start"] == NEXT_MON and b_after["early_finish"] == NEXT_TUE

    # Patch progress fields directly to in-progress.
    a_prog = patch_activity(
        client,
        headers,
        a["id"],
        status="in_progress",
        percent_complete=40,
        actual_start=MON,
        remaining_duration=3,
    )
    assert a_prog["status"] == "in_progress"
    assert a_prog["percent_complete"] == 40
    assert a_prog["remaining_duration"] == 3

    # Milestone conversion zeroes duration.
    ms = patch_activity(client, headers, b["id"], activity_type="milestone")
    assert ms["duration_days"] == 0
    assert ms["status"] == "not_started"

    # Due-date/data-date change via settings triggers recalc.
    settings_resp = client.patch(
        f"/api/planning/projects/{pid}/settings",
        json={"data_date": WED},
        headers=headers,
    )
    assert settings_resp.status_code == 200
    a_after = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    # Remaining 3 days resume from data date Wed => Wed, Thu, Fri.
    assert a_after["early_finish"] == FRI


# =========================================================================== #
# Permissions & tenant isolation
# =========================================================================== #
def test_planning_permissions_by_role(client):
    _, owner = register(client)
    _, viewer, _ = invite_and_accept(client, owner, "viewer@acme.com", "viewer", "Val Viewer")
    _, engineer, _ = invite_and_accept(
        client, owner, "engineer@acme.com", "site_engineer", "Eve Engineer"
    )
    _, finance, _ = invite_and_accept(client, owner, "finance@acme.com", "finance", "Fran Finance")
    _, procurement, _ = invite_and_accept(
        client, owner, "procure@acme.com", "procurement", "Pat Procurement"
    )
    project = make_project(client, owner)
    pid = project["id"]
    a = add_activity(client, owner, pid, name="A", duration_days=2)
    b = add_activity(client, owner, pid, name="B", duration_days=2)
    add_relationship(client, owner, pid, a["id"], b["id"])

    # Viewer: read-only.
    assert client.get(f"/api/planning/projects/{pid}/overview", headers=viewer).status_code == 200
    assert (
        client.post(
            f"/api/planning/projects/{pid}/activities",
            json={"name": "Nope"},
            headers=viewer,
        ).status_code
        == 403
    )
    assert client.post(f"/api/planning/projects/{pid}/schedule", headers=viewer).status_code == 403
    assert (
        client.post(f"/api/planning/projects/{pid}/baselines", json={"name": "B1"}, headers=viewer).status_code
        == 403
    )

    # Site engineer: progress updates, no activity writes, no approval.
    assert (
        client.post(
            f"/api/planning/projects/{pid}/activities",
            json={"name": "Nope"},
            headers=engineer,
        ).status_code
        == 403
    )
    update = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "weekly",
            "period_date": FRI,
            "entries": [{"activity_id": a["id"], "percent_complete": 50, "remaining_duration": 1}],
        },
        headers=engineer,
    )
    assert update.status_code == 201, update.text
    update_id = update.json()["id"]
    assert client.post(f"/api/planning/progress-updates/{update_id}/submit", headers=engineer).status_code == 200
    assert (
        client.post(f"/api/planning/progress-updates/{update_id}/approve", headers=engineer).status_code
        == 403
    )
    # Engineer cannot create baselines (needs planning.baseline).
    assert (
        client.post(
            f"/api/planning/projects/{pid}/baselines", json={"name": "B1"}, headers=engineer
        ).status_code
        == 403
    )

    # Finance: can approve progress and baselines, cost loading & EVM, no activity writes.
    approve = client.post(
        f"/api/planning/progress-updates/{update_id}/approve",
        json={"comment": "Verified on site"},
        headers=finance,
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["update"]["status"] == "approved"
    assert (
        client.post(
            f"/api/planning/projects/{pid}/activities", json={"name": "Nope"}, headers=finance
        ).status_code
        == 403
    )
    baseline = client.post(
        f"/api/planning/projects/{pid}/baselines",
        json={"name": "Baseline 1", "description": "Tender programme"},
        headers=owner,
    )
    assert baseline.status_code == 201, baseline.text
    baseline_id = baseline.json()["id"]
    assert (
        client.post(f"/api/planning/baselines/{baseline_id}/approve", headers=finance).status_code
        == 200
    )
    alloc = client.post(
        f"/api/planning/projects/{pid}/cost-allocations",
        json={"activity_id": a["id"], "amount": 1000, "cost_type": "labour"},
        headers=finance,
    )
    assert alloc.status_code == 201, alloc.text
    assert client.get(f"/api/planning/projects/{pid}/evm", headers=finance).status_code == 200
    # Finance lacks planning.progress.
    assert (
        client.post(
            f"/api/planning/projects/{pid}/progress-updates",
            json={"period_type": "weekly", "period_date": FRI},
            headers=finance,
        ).status_code
        == 403
    )
    # Finance lacks planning.write for baselines creation.
    assert (
        client.post(
            f"/api/planning/projects/{pid}/baselines", json={"name": "B2"}, headers=finance
        ).status_code
        == 403
    )

    # Procurement: resources only.
    resource = client.post(
        f"/api/planning/projects/{pid}/resources",
        json={"code": "LAB-01", "name": "Steel fixers", "resource_type": "labour"},
        headers=procurement,
    )
    assert resource.status_code == 201, resource.text
    assert (
        client.post(
            f"/api/planning/projects/{pid}/activities", json={"name": "Nope"}, headers=procurement
        ).status_code
        == 403
    )
    assignment = client.post(
        f"/api/planning/projects/{pid}/assignments",
        json={"activity_id": b["id"], "resource_id": resource.json()["id"], "units_per_day": 2},
        headers=procurement,
    )
    assert assignment.status_code == 201, assignment.text
    # Procurement cannot approve baselines.
    assert (
        client.post(f"/api/planning/baselines/{baseline_id}/approve", headers=procurement).status_code
        == 403
    )

    # Unauthenticated requests are rejected.
    assert client.get(f"/api/planning/projects/{pid}/overview").status_code == 401


def test_planning_company_isolation(client):
    _, headers_a = register(client, "Alpha Builders", "owner@alpha.com")
    _, headers_b = register(client, "Beta Builders", "owner@beta.com")
    project_a = make_project(client, headers_a, "ALP-1", "Alpha Tower")
    pid = project_a["id"]
    project_b = make_project(client, headers_b, "BET-1", "Beta Tower")
    pid_b = project_b["id"]

    a = add_activity(client, headers_a, pid, name="A", duration_days=2)
    b = add_activity(client, headers_a, pid, name="B", duration_days=2)
    rel = add_relationship(client, headers_a, pid, a["id"], b["id"])
    wbs = client.post(
        f"/api/planning/projects/{pid}/wbs", json={"name": "Root"}, headers=headers_a
    ).json()
    baseline = client.post(
        f"/api/planning/projects/{pid}/baselines", json={"name": "B1"}, headers=headers_a
    ).json()
    update = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "weekly",
            "period_date": FRI,
            "entries": [{"activity_id": a["id"], "percent_complete": 10}],
        },
        headers=headers_a,
    ).json()
    resource = client.post(
        f"/api/planning/projects/{pid}/resources",
        json={"code": "R1", "name": "Crew"},
        headers=headers_a,
    ).json()
    delay = client.post(
        f"/api/planning/projects/{pid}/delay-events",
        json={"title": "Rain", "event_date": FRI},
        headers=headers_a,
    ).json()
    scenario = client.post(
        f"/api/planning/projects/{pid}/scenarios",
        json={"name": "S1", "adjustments": []},
        headers=headers_a,
    ).json()

    # Cross-tenant project reads/writes all look like 404.
    for path in ("settings", "calendars", "wbs", "activities", "relationships", "gantt",
                 "critical-path", "overview", "baselines", "resources", "assignments",
                 "resources/histogram", "progress-updates", "delay-events", "delay-analysis",
                 "scenarios", "cost-loading", "evm", "cash-flow", "lookahead"):
        resp = client.get(f"/api/planning/projects/{pid}/{path}", headers=headers_b)
        assert resp.status_code == 404, f"GET {path} leaked: {resp.status_code} {resp.text}"
    assert (
        client.post(
            f"/api/planning/projects/{pid}/activities", json={"name": "Hack"}, headers=headers_b
        ).status_code
        == 404
    )

    # Cross-tenant record IDs also 404.
    assert client.get(f"/api/planning/activities/{a['id']}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/planning/activities/{a['id']}", json={"name": "Hacked"}, headers=headers_b
        ).status_code
        == 404
    )
    assert client.delete(f"/api/planning/activities/{a['id']}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/planning/wbs/{wbs['id']}", headers=headers_b).status_code == 404
    assert (
        client.delete(f"/api/planning/relationships/{rel['id']}", headers=headers_b).status_code
        == 404
    )
    assert client.get(f"/api/planning/baselines/{baseline['id']}", headers=headers_b).status_code == 404
    assert client.get(f"/api/planning/progress-updates/{update['id']}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/planning/resources/{resource['id']}", json={"name": "Hacked"}, headers=headers_b
        ).status_code
        == 404
    )
    assert client.get(f"/api/planning/delay-events/{delay['id']}", headers=headers_b).status_code == 404
    assert client.get(f"/api/planning/scenarios/{scenario['id']}", headers=headers_b).status_code == 404

    # Cross-tenant references inside a valid project are rejected as bad requests.
    act_b = add_activity(client, headers_b, pid_b, name="B activity", duration_days=1)
    cross_rel = client.post(
        f"/api/planning/projects/{pid_b}/relationships",
        json={"predecessor_id": act_b["id"], "successor_id": a["id"]},
        headers=headers_b,
    )
    assert cross_rel.status_code in (400, 404)
    cross_wbs = client.post(
        f"/api/planning/projects/{pid_b}/activities",
        json={"name": "Cross WBS", "wbs_id": wbs["id"]},
        headers=headers_b,
    )
    assert cross_wbs.status_code in (400, 404)
    cross_code = client.post(
        f"/api/planning/projects/{pid_b}/assignments",
        json={"activity_id": act_b["id"], "resource_id": resource["id"]},
        headers=headers_b,
    )
    assert cross_code.status_code in (400, 404)

    # B's portfolio only lists B's programme.
    portfolio_b = client.get("/api/planning/overview", headers=headers_b).json()
    assert [row["project_id"] for row in portfolio_b["items"]] == [pid_b]

    # A can still read its own data.
    assert client.get(f"/api/planning/activities/{a['id']}", headers=headers_a).status_code == 200

    # Audit trail records planning activity for A's company.
    audit_resp = client.get("/api/audit?page_size=100", headers=headers_a)
    if audit_resp.status_code == 200:
        actions = {row["action"] for row in audit_resp.json()["items"]}
        assert "planning.activity_created" in actions


# =========================================================================== #
# Baselines
# =========================================================================== #
def test_baseline_lifecycle_immutability_and_comparison(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]
    a = add_activity(client, headers, pid, name="A", duration_days=3)
    b = add_activity(client, headers, pid, name="B", duration_days=2)
    add_relationship(client, headers, pid, a["id"], b["id"])

    created = client.post(
        f"/api/planning/projects/{pid}/baselines",
        json={"name": "Baseline 1", "description": "Approved tender programme"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    baseline = created.json()
    assert baseline["status"] == "draft"
    assert baseline["activity_count"] == 2
    assert baseline["project_start"] == MON
    assert baseline["project_finish"] == FRI
    assert baseline["total_budget"] == 0

    dup = client.post(
        f"/api/planning/projects/{pid}/baselines",
        json={"name": "Baseline 1"},
        headers=headers,
    )
    assert dup.status_code == 409

    detail = client.get(f"/api/planning/baselines/{baseline['id']}", headers=headers).json()
    assert len(detail["activities"]) == 2
    assert detail["relationship_count"] == 1
    act_row = next(r for r in detail["activities"] if r["code"] == a["code"])
    assert act_row["start_date"] == MON and act_row["finish_date"] == WED

    # Draft baseline can be edited.
    draft_patch = client.patch(
        f"/api/planning/baselines/{baseline['id']}",
        json={"description": "Updated description"},
        headers=headers,
    )
    assert draft_patch.status_code == 200
    assert draft_patch.json()["description"] == "Updated description"

    # Approval makes it primary and immutable.
    approved = client.post(
        f"/api/planning/baselines/{baseline['id']}/approve",
        json={"comment": "Approved by steering group"},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["is_primary"] is True
    assert approved.json()["approved_by"]

    immutable = client.patch(
        f"/api/planning/baselines/{baseline['id']}",
        json={"name": "Hacked"},
        headers=headers,
    )
    assert immutable.status_code == 409
    assert "immutable" in immutable.json()["detail"].lower()
    reapprove = client.post(f"/api/planning/baselines/{baseline['id']}/approve", headers=headers)
    assert reapprove.status_code == 409
    reject_approved = client.post(
        f"/api/planning/baselines/{baseline['id']}/reject",
        json={"comment": "No"},
        headers=headers,
    )
    assert reject_approved.status_code == 409
    delete_blocked = client.delete(f"/api/planning/baselines/{baseline['id']}", headers=headers)
    assert delete_blocked.status_code == 409

    # Compare after schedule changes: finish variance and changed rows.
    patch_activity(client, headers, a["id"], duration_days=5)
    extra = add_activity(client, headers, pid, name="Added later", duration_days=1)
    compare = client.get(
        f"/api/planning/baselines/{baseline['id']}/compare", headers=headers
    )
    assert compare.status_code == 200, compare.text
    data = compare.json()
    assert data["summary"]["baseline_project_finish"] == FRI
    assert data["summary"]["current_project_finish"] > NEXT_MON
    assert data["summary"]["project_finish_variance_days"] >= 2
    assert data["summary"]["added_count"] == 1
    row_a = next(r for r in data["rows"] if r["code"] == a["code"])
    assert row_a["status"] == "changed"
    assert row_a["baseline_duration"] == 3 and row_a["current_duration"] == 5
    assert row_a["finish_variance_days"] == 2
    row_extra = next(r for r in data["rows"] if r["code"] == extra["code"])
    assert row_extra["status"] == "new"

    # A second baseline stays draft; approving it must not hijack primary.
    second = client.post(
        f"/api/planning/projects/{pid}/baselines",
        json={"name": "Baseline 2"},
        headers=headers,
    ).json()
    assert second["project_finish"] != baseline["project_finish"]
    approved2 = client.post(f"/api/planning/baselines/{second['id']}/approve", headers=headers)
    assert approved2.status_code == 200
    assert approved2.json()["is_primary"] is False
    listing = client.get(f"/api/planning/projects/{pid}/baselines", headers=headers).json()
    assert listing["total"] == 2
    assert listing["primary_baseline_id"] == baseline["id"]

    # Explicitly switching primary.
    switched = client.post(
        f"/api/planning/baselines/{second['id']}/set-primary", headers=headers
    )
    assert switched.status_code == 200
    listing = client.get(f"/api/planning/projects/{pid}/baselines", headers=headers).json()
    assert listing["primary_baseline_id"] == second["id"]
    primary = next(b for b in listing["items"] if b["id"] == second["id"])
    first = next(b for b in listing["items"] if b["id"] == baseline["id"])
    assert primary["is_primary"] is True and first["is_primary"] is False

    # Reject flow on a third draft.
    third = client.post(
        f"/api/planning/projects/{pid}/baselines", json={"name": "Baseline 3"}, headers=headers
    ).json()
    rejected = client.post(
        f"/api/planning/baselines/{third['id']}/reject",
        json={"comment": "Dates not agreed"},
        headers=headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["rejection_reason"] == "Dates not agreed"
    # Rejected baselines can be revised and approved later.
    assert (
        client.patch(
            f"/api/planning/baselines/{third['id']}", json={"name": "Baseline 3 revised"}, headers=headers
        ).status_code
        == 200
    )
    assert client.post(f"/api/planning/baselines/{third['id']}/approve", headers=headers).status_code == 200

    # Gantt exposes primary baseline bars.
    gantt = client.get(f"/api/planning/projects/{pid}/gantt", headers=headers).json()
    assert gantt["baseline"]["id"] == second["id"]
    assert len(gantt["baseline_activities"]) == 3

    # Deleting an approved baseline requires explicit authorization (owner/admin only).
    delete_rejected = client.delete(f"/api/planning/baselines/{third['id']}", headers=headers)
    assert delete_rejected.status_code == 409
    authorized = client.delete(
        f"/api/planning/baselines/{third['id']}", params={"authorize": True}, headers=headers
    )
    assert authorized.status_code == 204
    assert client.get(f"/api/planning/baselines/{third['id']}", headers=headers).status_code == 404

    # Deleting a draft baseline works without authorization.
    draft = client.post(
        f"/api/planning/projects/{pid}/baselines", json={"name": "Draft scratch"}, headers=headers
    ).json()
    assert client.delete(f"/api/planning/baselines/{draft['id']}", headers=headers).status_code == 204


# =========================================================================== #
# Progress updates & lookahead
# =========================================================================== #
def test_progress_update_workflow_and_lookahead(client):
    _, headers = register(client)
    project = make_project(client, headers)
    pid = project["id"]
    a = add_activity(client, headers, pid, name="A", duration_days=4)
    b = add_activity(client, headers, pid, name="B", duration_days=2)
    add_relationship(client, headers, pid, a["id"], b["id"])
    add_activity(client, headers, pid, name="C far future", duration_days=5, constraint_type="SNET", constraint_date="2026-02-02")

    # Draft update does not alter live actuals.
    created = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "weekly",
            "period_date": FRI,
            "title": "Week 1",
            "notes": "First weekly update",
            "entries": [
                {
                    "activity_id": a["id"],
                    "percent_complete": 50,
                    "actual_start": MON,
                    "remaining_duration": 2,
                    "notes": "Half done",
                }
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    update = created.json()
    assert update["status"] == "draft"
    assert update["entry_count"] == 1
    assert update["entries"][0]["activity_id"] == a["id"]
    a_live = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    assert a_live["status"] == "not_started" and a_live["percent_complete"] == 0

    # Duplicate activity entries are rejected.
    dup = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "weekly",
            "period_date": FRI,
            "entries": [
                {"activity_id": a["id"], "percent_complete": 10},
                {"activity_id": a["id"], "percent_complete": 20},
            ],
        },
        headers=headers,
    )
    assert dup.status_code == 400

    # Draft can be edited; entries replaced.
    edited = client.patch(
        f"/api/planning/progress-updates/{update['id']}",
        json={
            "notes": "First weekly update (edited)",
            "entries": [
                {
                    "activity_id": a["id"],
                    "percent_complete": 50,
                    "actual_start": MON,
                    "remaining_duration": 2,
                }
            ],
        },
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["notes"].endswith("(edited)")

    # Cannot approve a draft directly.
    assert client.post(f"/api/planning/progress-updates/{update['id']}/approve", headers=headers).status_code == 409

    submitted = client.post(f"/api/planning/progress-updates/{update['id']}/submit", headers=headers)
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"
    # Submitted updates are locked.
    assert (
        client.patch(
            f"/api/planning/progress-updates/{update['id']}",
            json={"notes": "Too late"},
            headers=headers,
        ).status_code
        == 409
    )
    assert client.delete(f"/api/planning/progress-updates/{update['id']}", headers=headers).status_code == 409

    approved = client.post(
        f"/api/planning/progress-updates/{update['id']}/approve",
        json={"comment": "Good progress"},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["update"]["status"] == "approved"
    assert body["update"]["review_comment"] == "Good progress"
    assert body["schedule"]["project_finish"] == "2026-02-06"

    a_after = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    assert a_after["status"] == "in_progress"
    assert a_after["percent_complete"] == 50
    assert a_after["actual_start"] == MON
    assert a_after["remaining_duration"] == 2
    # Data date advances to the approved update period and remaining work resumes from it.
    settings = client.get(f"/api/planning/projects/{pid}/settings", headers=headers).json()
    assert settings["data_date"] == FRI
    # A: remaining 2 days from Fri => Fri + Mon, finishes next Mon. B starts next Tue, finishes next Wed.
    assert a_after["early_finish"] == NEXT_MON
    b_after = client.get(f"/api/planning/activities/{b['id']}", headers=headers).json()
    assert b_after["early_start"] == "2026-01-13"
    assert b_after["early_finish"] == NEXT_WED

    proj = client.get(f"/api/projects/{project['id']}", headers=headers).json()
    assert proj["progress"] > 0

    # Rejection flow: submit then reject; edit returns to draft; delete allowed.
    second = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "daily",
            "period_date": NEXT_MON,
            "entries": [{"activity_id": a["id"], "percent_complete": 100, "actual_start": MON, "actual_finish": NEXT_MON}],
        },
        headers=headers,
    ).json()
    client.post(f"/api/planning/progress-updates/{second['id']}/submit", headers=headers)
    rejected = client.post(
        f"/api/planning/progress-updates/{second['id']}/reject",
        json={"comment": "Needs photos"},
        headers=headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    reopened = client.patch(
        f"/api/planning/progress-updates/{second['id']}",
        json={"notes": "Photos attached"},
        headers=headers,
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "draft"
    assert client.delete(f"/api/planning/progress-updates/{second['id']}", headers=headers).status_code == 204

    # Completing an activity through an approved update zeroes remaining duration.
    third = client.post(
        f"/api/planning/projects/{pid}/progress-updates",
        json={
            "period_type": "weekly",
            "period_date": "2026-01-16",
            "entries": [
                {
                    "activity_id": a["id"],
                    "percent_complete": 100,
                    "actual_start": MON,
                    "actual_finish": "2026-01-15",
                }
            ],
        },
        headers=headers,
    ).json()
    client.post(f"/api/planning/progress-updates/{third['id']}/submit", headers=headers)
    done = client.post(f"/api/planning/progress-updates/{third['id']}/approve", headers=headers)
    assert done.status_code == 200, done.text
    a_done = client.get(f"/api/planning/activities/{a['id']}", headers=headers).json()
    assert a_done["status"] == "completed"
    assert a_done["percent_complete"] == 100.0
    assert a_done["remaining_duration"] == 0
    assert a_done["actual_finish"] == "2026-01-15"

    # Listing with status filter.
    listing = client.get(
        f"/api/planning/projects/{pid}/progress-updates",
        params={"status": "approved"},
        headers=headers,
    ).json()
    assert listing["total"] == 2
    detail = client.get(f"/api/planning/progress-updates/{third['id']}", headers=headers).json()
    assert detail["entries"][0]["activity_code"] == a["code"]
    assert detail["entries"][0]["planned_duration"] == 4

    # Two or four week lookahead uses the data date and includes resources list.
    la2 = client.get(f"/api/planning/projects/{pid}/lookahead", params={"weeks": 2}, headers=headers).json()
    assert la2["weeks"] == 2
    assert la2["from_date"] == "2026-01-16"
    assert la2["to_date"] == "2026-01-30"
    codes = {row["code"] for row in la2["rows"]}
    assert b["code"] in codes
    assert "A0003" not in codes  # far-future activity excluded
    la4 = client.get(f"/api/planning/projects/{pid}/lookahead", params={"weeks": 4}, headers=headers).json()
    assert la4["to_date"] == "2026-02-13"
    assert "A0003" in {row["code"] for row in la4["rows"]}
