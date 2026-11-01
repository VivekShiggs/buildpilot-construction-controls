from __future__ import annotations

from tests.conftest import create_project, invite_and_accept, register


def test_dashboard_payload_for_owner(client):
    data, headers = register(client)
    project = create_project(client, headers)
    dashboard = client.get("/api/dashboard", headers=headers)
    assert dashboard.status_code == 200, dashboard.text
    body = dashboard.json()
    assert body["role"] == "owner"
    assert body["company"]["name"] == "Acme Builders"
    assert body["counts"]["projects"] == 1
    assert body["financials"]["contract_value"] == 1000000
    assert body["projects"][0]["id"] == project["id"]
    assert len(body["cash_flow"]) > 0
    assert body["recent_activity"]


def test_dashboard_is_role_aware(client):
    _, owner = register(client)
    _, pm, _ = invite_and_accept(client, owner, "pm@acme.com", "project_manager")
    _, site, _ = invite_and_accept(client, owner, "site@acme.com", "site_engineer")
    project = create_project(client, owner)

    team = client.get("/api/team", headers=owner).json()
    site_id = next(m["user_id"] for m in team if m["email"] == "site@acme.com")
    client.post(
        "/api/tasks",
        json={
            "project_id": project["id"],
            "title": "Site inspection",
            "assignee_id": site_id,
            "due_date": "2026-11-05",
        },
        headers=owner,
    )

    pm_dashboard = client.get("/api/dashboard", headers=pm).json()
    assert pm_dashboard["role"] == "project_manager"
    assert "finance.write" not in pm_dashboard["permissions"]
    assert "projects.write" in pm_dashboard["permissions"]

    site_dashboard = client.get("/api/dashboard", headers=site).json()
    assert site_dashboard["role"] == "site_engineer"
    assert len(site_dashboard["my_tasks"]) == 1
    assert site_dashboard["my_tasks"][0]["title"] == "Site inspection"


def test_approval_workflow_configuration(client):
    _, headers = register(client)
    invalid = client.post(
        "/api/approvals/workflows",
        json={
            "name": "Bad workflow",
            "entity_type": "expense",
            "min_amount": 0,
            "steps": [{"role": "viewer", "label": "Viewer"}],
        },
        headers=headers,
    )
    assert invalid.status_code == 400

    created = client.post(
        "/api/approvals/workflows",
        json={
            "name": "Large expense",
            "entity_type": "expense",
            "min_amount": 50000,
            "steps": [
                {"role": "project_manager", "label": "Project manager"},
                {"role": "finance", "label": "Finance"},
                {"role": "owner", "label": "Owner"},
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    workflow = created.json()
    assert len(workflow["steps"]) == 3
    assert workflow["steps"][0]["order"] == 1

    updated = client.patch(
        f"/api/approvals/workflows/{workflow['id']}",
        json={"is_active": False},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["is_active"] is False

    deleted = client.delete(f"/api/approvals/workflows/{workflow['id']}", headers=headers)
    assert deleted.status_code == 204

    # A workflow with approval history cannot be deleted.
    default = client.get("/api/approvals/workflows", headers=headers).json()[0]
    project = create_project(client, headers)
    expense = client.post(
        "/api/finance/expenses",
        json={
            "project_id": project["id"],
            "description": "Large expense",
            "amount": 9000,
            "expense_date": "2026-10-01",
        },
        headers=headers,
    ).json()
    client.post(f"/api/finance/expenses/{expense['id']}/submit", headers=headers)
    blocked = client.delete(f"/api/approvals/workflows/{default['id']}", headers=headers)
    assert blocked.status_code == 409


def test_team_isolation_and_last_owner_protection(client):
    _, owner = register(client)
    _, admin, _ = invite_and_accept(client, owner, "admin@acme.com", "admin")
    team = client.get("/api/team", headers=owner).json()
    owner_membership = next(m for m in team if m["role"] == "owner")

    # Admin cannot demote the only owner.
    demote = client.patch(
        f"/api/team/{owner_membership['id']}", json={"role": "viewer"}, headers=admin
    )
    assert demote.status_code == 400
