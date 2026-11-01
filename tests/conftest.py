from __future__ import annotations

import os
import tempfile
from pathlib import Path

TEST_ROOT = Path(tempfile.mkdtemp(prefix="buildpilot-tests-"))
os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-buildpilot-0123456789"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_ROOT / 'test.db'}"
os.environ["LOCAL_STORAGE_PATH"] = str(TEST_ROOT / "storage")
os.environ["AUTO_CREATE_TABLES"] = "true"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["ENABLE_API_DOCS"] = "true"
os.environ["LOGIN_MAX_ATTEMPTS"] = "5"

import pytest
from fastapi.testclient import TestClient

from backend.app.database import Base, engine
from backend.app.main import app
from backend.app.security import login_throttle

PASSWORD = "TestPass123!"


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    login_throttle.clear()
    with TestClient(app) as test_client:
        yield test_client
    login_throttle.clear()


def register(client: TestClient, company: str = "Acme Builders", email: str = "owner@acme.com"):
    response = client.post(
        "/api/auth/register",
        json={
            "company_name": company,
            "full_name": "Alex Owner",
            "email": email,
            "password": PASSWORD,
            "currency": "USD",
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Company-Id": data["active_company_id"],
    }
    return data, headers


def invite_and_accept(
    client: TestClient,
    owner_headers: dict,
    email: str,
    role: str,
    full_name: str = "New Member",
    password: str = PASSWORD,
):
    response = client.post(
        "/api/invitations", json={"email": email, "role": role}, headers=owner_headers
    )
    assert response.status_code == 201, response.text
    token = response.json()["invite_token"]
    accepted = client.post(
        "/api/invitations/accept",
        json={"token": token, "full_name": full_name, "password": password},
    )
    assert accepted.status_code == 200, accepted.text
    data = accepted.json()
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Company-Id": data["active_company_id"],
    }
    return data, headers, token


def create_project(client: TestClient, headers: dict, code: str = "PRJ-001", name: str = "Test Tower"):
    response = client.post(
        "/api/projects",
        json={
            "name": name,
            "code": code,
            "description": "A test project",
            "client_name": "Test Client",
            "location": "Testville",
            "status": "active",
            "contract_value": 1000000,
            "progress": 25,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_task(client: TestClient, headers: dict, project_id: str, **overrides):
    payload = {
        "project_id": project_id,
        "title": "Pour slab",
        "description": "Level 2 slab",
        "status": "todo",
        "priority": "high",
        "due_date": "2026-12-01",
        "progress": 0,
    }
    payload.update(overrides)
    response = client.post("/api/tasks", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_budget(client: TestClient, headers: dict, project_id: str):
    response = client.post(
        "/api/budgets",
        json={
            "project_id": project_id,
            "name": "Main budget",
            "version": "v1",
            "status": "approved",
            "contingency_pct": 10,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()
