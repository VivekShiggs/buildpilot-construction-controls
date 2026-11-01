from __future__ import annotations

from tests.conftest import create_project, invite_and_accept, register


def test_invitation_lifecycle_and_permissions(client):
    _, owner = register(client)
    invitation = client.post(
        "/api/invitations",
        json={"email": "pm@acme.com", "role": "project_manager"},
        headers=owner,
    )
    assert invitation.status_code == 201, invitation.text
    token = invitation.json()["invite_token"]
    assert token

    preview = client.get("/api/invitations/preview", params={"token": token})
    assert preview.status_code == 200
    assert preview.json()["valid"] is True
    assert preview.json()["company_name"] == "Acme Builders"

    accepted = client.post(
        "/api/invitations/accept",
        json={"token": token, "full_name": "Pat Manager", "password": "TestPass123!"},
    )
    assert accepted.status_code == 200, accepted.text
    pm_headers = {
        "Authorization": f"Bearer {accepted.json()['access_token']}",
        "X-Company-Id": accepted.json()["active_company_id"],
    }

    # Invitation cannot be reused.
    reused = client.post(
        "/api/invitations/accept",
        json={"token": token, "password": "TestPass123!"},
    )
    assert reused.status_code == 400

    # Project managers cannot invite users.
    forbidden = client.post(
        "/api/invitations",
        json={"email": "other@acme.com", "role": "viewer"},
        headers=pm_headers,
    )
    assert forbidden.status_code == 403

    # Invited member appears on the team with the right role.
    team = client.get("/api/team", headers=owner).json()
    roles = {member["email"]: member["role"] for member in team}
    assert roles["pm@acme.com"] == "project_manager"


def test_revoked_invitation_cannot_be_accepted(client):
    _, owner = register(client)
    invitation = client.post(
        "/api/invitations",
        json={"email": "revoked@acme.com", "role": "viewer"},
        headers=owner,
    ).json()
    revoked = client.post(f"/api/invitations/{invitation['id']}/revoke", headers=owner)
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"

    accepted = client.post(
        "/api/invitations/accept",
        json={"token": invitation["invite_token"], "full_name": "Revoked User", "password": "TestPass123!"},
    )
    assert accepted.status_code == 400


def test_role_matrix_for_writes(client):
    data, owner = register(client)
    _, pm, _ = invite_and_accept(client, owner, "pm@acme.com", "project_manager")
    _, finance_user, _ = invite_and_accept(client, owner, "finance@acme.com", "finance")
    _, site, _ = invite_and_accept(client, owner, "site@acme.com", "site_engineer")
    _, procurement, _ = invite_and_accept(client, owner, "procurement@acme.com", "procurement")

    project = create_project(client, owner, "ROLE-1", "Role Test Project")

    # Project manager: projects, tasks, budgets, PRs; not finance writes or admin.
    assert (
        client.post("/api/projects", json={"name": "PM Project", "code": "PM-1"}, headers=pm).status_code
        == 201
    )
    assert (
        client.post(
            "/api/finance/expenses",
            json={
                "project_id": project["id"],
                "description": "PM expense",
                "amount": 50,
                "expense_date": "2026-10-01",
            },
            headers=pm,
        ).status_code
        == 403
    )
    assert client.get("/api/invitations", headers=pm).status_code == 403

    # Finance: expenses and budgets; not procurement or admin.
    assert (
        client.post(
            "/api/finance/expenses",
            json={
                "project_id": project["id"],
                "description": "Finance expense",
                "amount": 50,
                "expense_date": "2026-10-01",
            },
            headers=finance_user,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/procurement/purchase-requests",
            json={
                "project_id": project["id"],
                "title": "Finance should not buy",
                "items": [{"description": "Item", "quantity": 1, "estimated_unit_price": 10}],
            },
            headers=finance_user,
        ).status_code
        == 403
    )

    # Procurement: suppliers and LPOs; not expenses.
    assert (
        client.post("/api/suppliers", json={"name": "Procurement Supplier"}, headers=procurement).status_code
        == 201
    )
    assert (
        client.post(
            "/api/finance/expenses",
            json={
                "project_id": project["id"],
                "description": "Procurement expense",
                "amount": 50,
                "expense_date": "2026-10-01",
            },
            headers=procurement,
        ).status_code
        == 403
    )

    # Site engineer: tasks and site reports; not budgets.
    assert (
        client.post(
            "/api/tasks",
            json={"project_id": project["id"], "title": "Site task"},
            headers=site,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/budgets",
            json={"project_id": project["id"], "name": "Site budget"},
            headers=site,
        ).status_code
        == 403
    )

    # Owner can change member roles.
    team = client.get("/api/team", headers=owner).json()
    procurement_member = next(m for m in team if m["email"] == "procurement@acme.com")
    promoted = client.patch(
        f"/api/team/{procurement_member['id']}",
        json={"role": "admin"},
        headers=owner,
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    # Users cannot change their own role.
    owner_member = next(m for m in team if m["email"] == "owner@acme.com")
    assert (
        client.patch(
            f"/api/team/{owner_member['id']}", json={"role": "viewer"}, headers=owner
        ).status_code
        == 400
    )
