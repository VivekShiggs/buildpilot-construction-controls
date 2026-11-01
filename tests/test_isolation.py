from __future__ import annotations

from tests.conftest import create_project, invite_and_accept, register


def test_company_data_isolation(client):
    data_a, headers_a = register(client, "Alpha Builders", "owner@alpha.com")
    data_b, headers_b = register(client, "Beta Builders", "owner@beta.com")
    project = create_project(client, headers_a, "ALP-1", "Alpha Tower")

    # B cannot read A's project.
    assert client.get(f"/api/projects/{project['id']}", headers=headers_b).status_code == 404
    # A cannot select B's company context.
    forged = {"Authorization": headers_a["Authorization"], "X-Company-Id": data_b["active_company_id"]}
    assert client.get("/api/projects", headers=forged).status_code == 403
    # Lists never leak across tenants.
    b_projects = client.get("/api/projects", headers=headers_b).json()
    assert b_projects["total"] == 0


def test_multi_company_membership_requires_explicit_header(client):
    data_a, headers_a = register(client, "Alpha Builders", "owner@alpha.com")
    _, headers_b = register(client, "Beta Builders", "owner@beta.com")

    # Invite the Alpha owner to Beta. Accepting an existing account requires its password.
    invitation = client.post(
        "/api/invitations",
        json={"email": "owner@alpha.com", "role": "finance"},
        headers=headers_b,
    )
    assert invitation.status_code == 201
    token = invitation.json()["invite_token"]
    accepted = client.post(
        "/api/invitations/accept",
        json={"token": token, "password": "TestPass123!"},
    )
    assert accepted.status_code == 200, accepted.text
    assert len(accepted.json()["memberships"]) == 2

    auth_only = {"Authorization": headers_a["Authorization"]}
    ambiguous = client.get("/api/projects", headers=auth_only)
    assert ambiguous.status_code == 400
    assert "X-Company-Id" in ambiguous.text

    scoped = client.get("/api/projects", headers=headers_a)
    assert scoped.status_code == 200


def test_cross_tenant_links_rejected(client):
    _, headers_a = register(client, "Alpha Builders", "owner@alpha.com")
    _, headers_b = register(client, "Beta Builders", "owner@beta.com")
    project = create_project(client, headers_a, "ALP-1", "Alpha Tower")
    supplier_b = client.post(
        "/api/suppliers",
        json={"name": "Beta Supplier"},
        headers=headers_b,
    ).json()

    response = client.post(
        "/api/finance/expenses",
        json={
            "project_id": project["id"],
            "supplier_id": supplier_b["id"],
            "description": "Cross tenant attempt",
            "amount": 100,
            "expense_date": "2026-10-01",
        },
        headers=headers_a,
    )
    assert response.status_code == 400
    assert "Supplier not found" in response.text


def test_document_isolation(client):
    _, headers_a = register(client, "Alpha Builders", "owner@alpha.com")
    _, headers_b = register(client, "Beta Builders", "owner@beta.com")
    upload = client.post(
        "/api/documents",
        files={"file": ("secret.txt", b"alpha confidential", "text/plain")},
        data={"category": "Legal"},
        headers=headers_a,
    )
    assert upload.status_code == 201, upload.text
    document_id = upload.json()["id"]

    assert client.get(f"/api/documents/{document_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/documents/{document_id}/download", headers=headers_b).status_code == 404
    download = client.get(f"/api/documents/{document_id}/download", headers=headers_a)
    assert download.status_code == 200
    assert download.content == b"alpha confidential"


def test_viewer_cannot_write_across_modules(client):
    _, owner = register(client, "Alpha Builders", "owner@alpha.com")
    _, viewer, _ = invite_and_accept(client, owner, "viewer@alpha.com", "viewer")
    project = create_project(client, owner, "ALP-1", "Alpha Tower")

    assert client.get("/api/projects", headers=viewer).status_code == 200
    assert client.post("/api/projects", json={"name": "Nope", "code": "N-1"}, headers=viewer).status_code == 403
    assert (
        client.post(
            "/api/tasks",
            json={"project_id": project["id"], "title": "Nope"},
            headers=viewer,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/suppliers", json={"name": "Nope"}, headers=viewer
        ).status_code
        == 403
    )
    assert client.get("/api/finance/expenses", headers=viewer).status_code == 200
