from __future__ import annotations

from tests.conftest import create_project, create_task, invite_and_accept, register


def test_project_crud_and_validation(client):
    _, headers = register(client)
    project = create_project(client, headers)
    assert project["code"] == "PRJ-001"

    duplicate = client.post(
        "/api/projects",
        json={"name": "Duplicate", "code": "prj-001"},
        headers=headers,
    )
    assert duplicate.status_code == 409

    invalid_dates = client.post(
        "/api/projects",
        json={
            "name": "Bad dates",
            "code": "BAD-1",
            "start_date": "2026-12-01",
            "end_date": "2026-11-01",
        },
        headers=headers,
    )
    assert invalid_dates.status_code == 400

    updated = client.patch(
        f"/api/projects/{project['id']}",
        json={"status": "completed", "progress": 100},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "completed"
    assert updated.json()["progress"] == 100

    listing = client.get("/api/projects", headers=headers, params={"search": "Test Tower"})
    assert listing.json()["total"] == 1

    deleted = client.delete(f"/api/projects/{project['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/projects/{project['id']}", headers=headers).status_code == 404


def test_task_assignment_and_completion(client):
    _, headers = register(client)
    _, site, _ = invite_and_accept(client, headers, "site@acme.com", "site_engineer")
    project = create_project(client, headers)

    team = client.get("/api/team", headers=headers).json()
    site_id = next(m["user_id"] for m in team if m["email"] == "site@acme.com")

    task = create_task(client, headers, project["id"], assignee_id=site_id)
    assert task["assignee_name"] == "New Member"

    invalid = client.post(
        "/api/tasks",
        json={"project_id": project["id"], "title": "Bad assignee", "assignee_id": "missing"},
        headers=headers,
    )
    assert invalid.status_code == 400

    done = client.patch(
        f"/api/tasks/{task['id']}", json={"status": "done"}, headers=headers
    )
    assert done.status_code == 200
    assert done.json()["progress"] == 100

    reopen = client.patch(
        f"/api/tasks/{task['id']}", json={"status": "in_progress", "progress": 40}, headers=headers
    )
    assert reopen.json()["progress"] == 40

    filtered = client.get(
        "/api/tasks", headers=headers, params={"project_id": project["id"], "status": "in_progress"}
    )
    assert filtered.json()["total"] == 1

    # Site engineer (assignee) can update their task.
    assert (
        client.patch(f"/api/tasks/{task['id']}", json={"progress": 60}, headers=site).status_code
        == 200
    )


def test_project_summary_and_members(client):
    _, headers = register(client)
    _, pm, _ = invite_and_accept(client, headers, "pm@acme.com", "project_manager")
    project = create_project(client, headers)
    create_task(client, headers, project["id"])
    create_task(client, headers, project["id"], title="Done task", status="done")

    team = client.get("/api/team", headers=headers).json()
    pm_id = next(m["user_id"] for m in team if m["email"] == "pm@acme.com")
    added = client.post(
        f"/api/projects/{project['id']}/members",
        json={"user_id": pm_id, "project_role": "Project lead"},
        headers=headers,
    )
    assert added.status_code == 201
    member_id = added.json()["id"]

    members = client.get(f"/api/projects/{project['id']}/members", headers=headers).json()
    assert members[0]["project_role"] == "Project lead"

    summary = client.get(f"/api/projects/{project['id']}/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["tasks"]["total"] == 2
    assert body["tasks"]["done"] == 1
    assert body["counts"]["members"] == 1

    removed = client.delete(
        f"/api/projects/{project['id']}/members/{member_id}", headers=headers
    )
    assert removed.status_code == 204


def test_building_model_viewer_data(client):
    _, headers = register(client)
    project = create_project(client, headers)

    model = client.get(f"/api/projects/{project['id']}/model", headers=headers)
    assert model.status_code == 200
    assert model.json()["is_default"] is True
    assert len(model.json()["model"]["floors"]) >= 4

    payload = {
        "name": "Custom Tower",
        "notes": "Two floor concept",
        "floors": [
            {"name": "Ground", "elevation": 0, "width": 20, "depth": 12, "height": 3.4},
            {"name": "Level 1", "elevation": 3.4, "width": 18, "depth": 12, "height": 3.2},
        ],
    }
    saved = client.put(f"/api/projects/{project['id']}/model", json=payload, headers=headers)
    assert saved.status_code == 200
    assert saved.json()["is_default"] is False

    reread = client.get(f"/api/projects/{project['id']}/model", headers=headers)
    assert reread.json()["model"]["name"] == "Custom Tower"
    assert len(reread.json()["model"]["floors"]) == 2

    # Viewers can read the model but cannot edit it.
    _, viewer, _ = invite_and_accept(client, headers, "viewer@acme.com", "viewer")
    assert client.get(f"/api/projects/{project['id']}/model", headers=viewer).status_code == 200
    assert (
        client.put(f"/api/projects/{project['id']}/model", json=payload, headers=viewer).status_code
        == 403
    )
