from __future__ import annotations

from tests.conftest import PASSWORD, register


def test_register_login_and_me(client):
    data, headers = register(client)
    assert data["user"]["email"] == "owner@acme.com"
    assert data["memberships"][0]["role"] == "owner"
    assert data["active_company_id"] == data["memberships"][0]["company_id"]
    assert "password" not in str(data).lower() or "password_hash" not in str(data)

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["role"] == "owner"
    assert body["active_company"]["name"] == "Acme Builders"
    assert "projects.delete" in body["permissions"]

    login = client.post(
        "/api/auth/login", json={"email": "owner@acme.com", "password": PASSWORD}
    )
    assert login.status_code == 200
    assert login.json()["access_token"]


def test_duplicate_registration_and_weak_password(client):
    register(client)
    duplicate = client.post(
        "/api/auth/register",
        json={
            "company_name": "Another Co",
            "full_name": "Someone Else",
            "email": "owner@acme.com",
            "password": PASSWORD,
        },
    )
    assert duplicate.status_code == 409

    weak = client.post(
        "/api/auth/register",
        json={
            "company_name": "Weak Co",
            "full_name": "Weak User",
            "email": "weak@acme.com",
            "password": "short",
        },
    )
    assert weak.status_code == 422


def test_failed_login_throttling(client):
    register(client)
    for _ in range(5):
        response = client.post(
            "/api/auth/login",
            json={"email": "owner@acme.com", "password": "WrongPass123!"},
        )
        assert response.status_code == 401
    blocked = client.post(
        "/api/auth/login",
        json={"email": "owner@acme.com", "password": PASSWORD},
    )
    assert blocked.status_code == 429


def test_password_change_revokes_existing_token(client):
    data, headers = register(client)
    old_token = data["access_token"]
    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewTestPass456!"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text

    old_headers = {"Authorization": f"Bearer {old_token}", "X-Company-Id": data["active_company_id"]}
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401

    relogin = client.post(
        "/api/auth/login", json={"email": "owner@acme.com", "password": "NewTestPass456!"}
    )
    assert relogin.status_code == 200


def test_authentication_is_required(client):
    assert client.get("/api/projects").status_code == 401
    assert (
        client.get("/api/projects", headers={"Authorization": "Bearer not-a-token"}).status_code
        == 401
    )


def test_health_and_security_headers(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["environment"] == "test"

    _, headers = register(client)
    response = client.get("/api/projects", headers=headers)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def test_registration_creates_default_workflows(client):
    _, headers = register(client)
    workflows = client.get("/api/approvals/workflows", headers=headers).json()
    types = {workflow["entity_type"] for workflow in workflows}
    assert types == {"expense", "purchase_request", "lpo"}
    assert all(workflow["steps"] for workflow in workflows)
