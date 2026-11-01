from __future__ import annotations

from tests.conftest import create_budget, create_project, invite_and_accept, register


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
    return response.json()


def create_expense(client, headers, project_id, amount=1000, **overrides):
    payload = {
        "project_id": project_id,
        "description": "Site materials",
        "category": "Materials",
        "amount": amount,
        "expense_date": "2026-10-15",
    }
    payload.update(overrides)
    response = client.post("/api/finance/expenses", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def submit_expense(client, headers, expense_id):
    response = client.post(f"/api/finance/expenses/{expense_id}/submit", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_budget_boq_calculation_and_export(client):
    _, headers = register(client)
    project = create_project(client, headers)
    budget = create_budget(client, headers, project["id"])
    assert budget["total_amount"] == 0

    after_first = add_budget_item(client, headers, budget["id"])
    assert after_first["items"][0]["amount"] == 1000
    assert after_first["total_amount"] == 1100

    second = add_budget_item(
        client, headers, budget["id"], code="02.10", description="Rebar", quantity=5, rate=100
    )
    assert second["total_amount"] == 1650

    item_id = second["items"][0]["id"]
    updated = client.patch(
        f"/api/budgets/{budget['id']}/items/{item_id}",
        json={"quantity": 20},
        headers=headers,
    )
    assert updated.json()["items"][0]["amount"] == 2000
    assert updated.json()["total_amount"] == 2750  # (1000 + 2000) * 1.10, rounded

    approved = client.post(f"/api/budgets/{budget['id']}/approve", headers=headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    exported = client.get(f"/api/budgets/{budget['id']}/export.csv", headers=headers)
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert "BOQ" in exported.headers["content-disposition"]
    assert "Concrete" in exported.text


def test_expense_auto_approval_below_threshold(client):
    _, headers = register(client)
    project = create_project(client, headers)
    expense = create_expense(client, headers, project["id"], amount=1200)
    assert expense["status"] == "draft"
    submitted = submit_expense(client, headers, expense["id"])
    assert submitted["status"] == "approved"
    assert submitted["approved_at"]

    # Below-threshold items are not queued for approval.
    assert client.get("/api/approvals", headers=headers).json()["total"] == 0


def test_expense_approval_workflow_and_payment(client):
    _, owner = register(client)
    _, pm, _ = invite_and_accept(client, owner, "pm@acme.com", "project_manager")
    _, finance_user, _ = invite_and_accept(client, owner, "finance@acme.com", "finance")
    project = create_project(client, owner)
    expense = create_expense(client, owner, project["id"], amount=7200)
    submitted = submit_expense(client, owner, expense["id"])
    assert submitted["status"] == "submitted"

    approvals = client.get("/api/approvals", headers=owner, params={"status": "pending"}).json()
    assert approvals["total"] == 1
    request = approvals["items"][0]
    assert request["current_role"] == "project_manager"
    assert request["amount"] == 7200

    # Finance cannot skip the first step.
    assert (
        client.post(
            f"/api/approvals/{request['id']}/decision",
            json={"decision": "approved"},
            headers=finance_user,
        ).status_code
        == 403
    )

    pm_action = client.post(
        f"/api/approvals/{request['id']}/decision",
        json={"decision": "approved", "comment": "Programme verified"},
        headers=pm,
    )
    assert pm_action.status_code == 200, pm_action.text
    assert pm_action.json()["status"] == "pending"
    assert pm_action.json()["current_step"] == 2
    assert pm_action.json()["current_role"] == "finance"

    finance_action = client.post(
        f"/api/approvals/{request['id']}/decision",
        json={"decision": "approved", "comment": "Budget confirmed"},
        headers=finance_user,
    )
    assert finance_action.status_code == 200
    assert finance_action.json()["status"] == "approved"
    assert len(finance_action.json()["actions"]) == 2

    expenses = client.get("/api/finance/expenses", headers=owner).json()["items"]
    assert expenses[0]["status"] == "approved"

    paid = client.post(f"/api/finance/expenses/{expense['id']}/pay", headers=finance_user)
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"

    # Completed approvals cannot be acted on again.
    assert (
        client.post(
            f"/api/approvals/{request['id']}/decision",
            json={"decision": "rejected"},
            headers=finance_user,
        ).status_code
        == 409
    )


def test_rejection_flow(client):
    _, owner = register(client)
    _, pm, _ = invite_and_accept(client, owner, "pm@acme.com", "project_manager")
    project = create_project(client, owner)
    expense = create_expense(client, owner, project["id"], amount=9000)
    submit_expense(client, owner, expense["id"])
    request = client.get("/api/approvals", headers=owner, params={"status": "pending"}).json()["items"][0]

    rejected = client.post(
        f"/api/approvals/{request['id']}/decision",
        json={"decision": "rejected", "comment": "Missing quotation"},
        headers=pm,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    expenses = client.get("/api/finance/expenses", headers=owner).json()["items"]
    assert expenses[0]["status"] == "rejected"

    # A rejected expense can be resubmitted, creating a fresh approval request.
    resubmitted = submit_expense(client, owner, expense["id"])
    assert resubmitted["status"] == "submitted"
    pending = client.get("/api/approvals", headers=owner, params={"status": "pending"}).json()
    assert pending["total"] == 1
    assert pending["items"][0]["id"] != request["id"]


def test_forecast_and_commitments(client):
    _, headers = register(client)
    project = create_project(client, headers)
    create_budget(client, headers, project["id"])
    expense = create_expense(client, headers, project["id"], amount=3000)
    submit_expense(client, headers, expense["id"])

    commitment = client.post(
        "/api/finance/commitments",
        json={
            "project_id": project["id"],
            "description": "Steel package",
            "amount": 20000,
            "committed_date": "2026-11-15",
        },
        headers=headers,
    )
    assert commitment.status_code == 201, commitment.text

    forecast = client.get(
        "/api/finance/forecast", headers=headers, params={"project_id": project["id"]}
    )
    assert forecast.status_code == 200
    body = forecast.json()
    assert body["totals"]["actual_spend"] == 3000
    assert body["totals"]["committed"] == 20000
    assert len(body["series"]) == 12
    assert any(point["month"] == "2026-10" for point in body["series"])

    summary = client.get("/api/finance/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["actual"] == 3000
    assert summary.json()["committed"] == 20000


def test_owner_can_override_approval_step(client):
    _, owner = register(client)
    project = create_project(client, owner)
    expense = create_expense(client, owner, project["id"], amount=8000)
    submit_expense(client, owner, expense["id"])
    request = client.get("/api/approvals", headers=owner, params={"status": "pending"}).json()["items"][0]

    # Owner is not the required project manager but may override, audited in comment.
    override = client.post(
        f"/api/approvals/{request['id']}/decision",
        json={"decision": "approved", "comment": "Owner approval"},
        headers=owner,
    )
    assert override.status_code == 200
    assert "override" in override.json()["actions"][0]["comment"].lower()
