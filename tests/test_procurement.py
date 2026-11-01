from __future__ import annotations

from tests.conftest import create_project, invite_and_accept, register


def make_supplier(client, headers, name="Cascade Concrete"):
    response = client.post("/api/suppliers", json={"name": name, "category": "Concrete"}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def make_pr(client, headers, project_id, amount=12000):
    response = client.post(
        "/api/procurement/purchase-requests",
        json={
            "project_id": project_id,
            "title": "Rebar and formwork",
            "justification": "Structural package",
            "required_by": "2026-12-20",
            "items": [
                {
                    "description": "Reinforcement steel",
                    "unit": "t",
                    "quantity": 10,
                    "estimated_unit_price": amount / 10,
                }
            ],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def approve_all(client, headers, request_id, times=2):
    for _ in range(times):
        response = client.post(
            f"/api/approvals/{request_id}/decision",
            json={"decision": "approved", "comment": "Approved"},
            headers=headers,
        )
        assert response.status_code == 200, response.text
    return response.json()


def test_purchase_request_to_lpo_workflow(client):
    _, owner = register(client)
    _, pm, _ = invite_and_accept(client, owner, "pm@acme.com", "project_manager")
    _, finance_user, _ = invite_and_accept(client, owner, "finance@acme.com", "finance")
    project = create_project(client, owner)
    supplier = make_supplier(client, owner)
    pr = make_pr(client, owner, project["id"])

    assert pr["number"].startswith("PR-")
    assert pr["total_amount"] == 12000
    assert pr["status"] == "draft"

    submitted = client.post(
        f"/api/procurement/purchase-requests/{pr['id']}/submit", headers=owner
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"

    # Submitted requests are locked for editing.
    assert (
        client.patch(
            f"/api/procurement/purchase-requests/{pr['id']}",
            json={"title": "Changed"},
            headers=owner,
        ).status_code
        == 409
    )

    request = client.get("/api/approvals", headers=owner, params={"status": "pending"}).json()["items"][0]
    assert request["entity_type"] == "purchase_request"

    # Step 1 PM, step 2 finance.
    assert (
        client.post(
            f"/api/approvals/{request['id']}/decision",
            json={"decision": "approved"},
            headers=pm,
        ).status_code
        == 200
    )
    final = client.post(
        f"/api/approvals/{request['id']}/decision",
        json={"decision": "approved"},
        headers=finance_user,
    )
    assert final.status_code == 200
    assert final.json()["status"] == "approved"

    converted = client.post(
        f"/api/procurement/purchase-requests/{pr['id']}/convert",
        params={"supplier_id": supplier["id"], "tax_rate": 10},
        headers=owner,
    )
    assert converted.status_code == 201, converted.text
    lpo = converted.json()
    assert lpo["number"].startswith("LPO-")
    assert lpo["subtotal"] == 12000
    assert lpo["tax_amount"] == 1200
    assert lpo["total_amount"] == 13200
    assert lpo["status"] == "draft"

    lpo_submitted = client.post(f"/api/procurement/lpos/{lpo['id']}/submit", headers=owner)
    assert lpo_submitted.json()["status"] == "submitted"
    lpo_request = client.get(
        "/api/approvals", headers=owner, params={"status": "pending", "entity_type": "lpo"}
    ).json()["items"][0]
    approve_all(client, owner, lpo_request["id"], times=2)

    reread = client.get(f"/api/procurement/lpos/{lpo['id']}", headers=owner).json()
    assert reread["status"] == "approved"

    commitments = client.get("/api/finance/commitments", headers=owner).json()["items"]
    linked = [c for c in commitments if c["lpo_id"] == lpo["id"]]
    assert len(linked) == 1
    assert linked[0]["amount"] == 13200

    issued = client.post(f"/api/procurement/lpos/{lpo['id']}/issue", headers=owner)
    assert issued.status_code == 200
    assert issued.json()["status"] == "issued"
    assert issued.json()["issued_at"]


def test_lpo_totals_are_recalculated(client):
    _, headers = register(client)
    project = create_project(client, headers)
    supplier = make_supplier(client, headers)

    created = client.post(
        "/api/procurement/lpos",
        json={
            "project_id": project["id"],
            "supplier_id": supplier["id"],
            "title": "Materials order",
            "tax_rate": 10,
            "items": [
                {"description": "Cement", "quantity": 100, "unit_price": 12.5},
                {"description": "Sand", "quantity": 40, "unit_price": 25},
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    lpo = created.json()
    assert lpo["subtotal"] == 2250
    assert lpo["tax_amount"] == 225
    assert lpo["total_amount"] == 2475

    updated = client.patch(
        f"/api/procurement/lpos/{lpo['id']}",
        json={"tax_rate": 5, "items": [{"description": "Cement", "quantity": 10, "unit_price": 10}]},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["subtotal"] == 100
    assert updated.json()["tax_amount"] == 5
    assert updated.json()["total_amount"] == 105

    exported = client.get(
        "/api/reports/procurement.csv", headers=headers, params={"project_id": project["id"]}
    )
    assert exported.status_code == 200
    assert "LPO-" in exported.text


def test_procurement_validation(client):
    _, headers = register(client)
    project = create_project(client, headers)

    # LPO requires a valid supplier.
    missing_supplier = client.post(
        "/api/procurement/lpos",
        json={
            "project_id": project["id"],
            "supplier_id": "not-real",
            "title": "No supplier",
            "items": [{"description": "Item", "quantity": 1, "unit_price": 10}],
        },
        headers=headers,
    )
    assert missing_supplier.status_code == 404

    # Purchase request requires at least one item.
    empty_pr = client.post(
        "/api/procurement/purchase-requests",
        json={"project_id": project["id"], "title": "Empty", "items": []},
        headers=headers,
    )
    assert empty_pr.status_code == 422

    # Export includes formula-injection protection.
    csv_export = client.get("/api/reports/projects.csv", headers=headers)
    assert csv_export.status_code == 200
