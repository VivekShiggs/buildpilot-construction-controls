from __future__ import annotations

from tests.conftest import create_project, invite_and_accept, register


def test_document_upload_download_and_delete(client):
    _, headers = register(client)
    uploaded = client.post(
        "/api/documents",
        files={"file": ("../../site plan.txt", b"Private site plan", "text/plain")},
        data={"category": "Drawings"},
        headers=headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    document = uploaded.json()
    assert document["name"] == "site plan.txt"
    assert document["size_bytes"] == len(b"Private site plan")
    assert document["checksum"]

    listing = client.get("/api/documents", headers=headers, params={"category": "Drawings"})
    assert listing.json()["total"] == 1

    download = client.get(f"/api/documents/{document['id']}/download", headers=headers)
    assert download.status_code == 200
    assert download.content == b"Private site plan"
    assert "attachment" in download.headers["content-disposition"]

    rejected = client.post(
        "/api/documents",
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        headers=headers,
    )
    assert rejected.status_code == 400

    deleted = client.delete(f"/api/documents/{document['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/documents/{document['id']}", headers=headers).status_code == 404


def test_site_report_photo_attachment(client):
    _, headers = register(client)
    project = create_project(client, headers)
    report = client.post(
        "/api/site-reports",
        json={
            "project_id": project["id"],
            "report_date": "2026-10-20",
            "weather": "Clear",
            "workforce_count": 42,
            "work_completed": "Slab poured",
            "progress_percent": 33,
        },
        headers=headers,
    )
    assert report.status_code == 201, report.text
    report_id = report.json()["id"]

    photo = client.post(
        "/api/documents",
        files={"file": ("progress.jpg", b"\xff\xd8\xff\xe0fakejpeg", "image/jpeg")},
        data={"entity_type": "site_report", "entity_id": report_id, "category": "Site photo"},
        headers=headers,
    )
    assert photo.status_code == 201, photo.text
    assert photo.json()["project_id"] == project["id"]

    reread = client.get(f"/api/site-reports/{report_id}", headers=headers).json()
    assert reread["photo_count"] == 1

    # Project progress follows the latest site report.
    project_after = client.get(f"/api/projects/{project['id']}", headers=headers).json()
    assert project_after["progress"] == 33

    future = client.post(
        "/api/site-reports",
        json={
            "project_id": project["id"],
            "report_date": "2099-01-01",
            "work_completed": "Time travel",
            "progress_percent": 99,
        },
        headers=headers,
    )
    assert future.status_code == 400


def test_csv_exports_and_formula_injection(client):
    _, headers = register(client)
    project = create_project(client, headers)
    client.post(
        "/api/finance/expenses",
        json={
            "project_id": project["id"],
            "description": "=SUM(A1:A9)",
            "category": "General",
            "amount": 100,
            "expense_date": "2026-10-01",
        },
        headers=headers,
    )

    exported = client.get("/api/reports/financial.csv", headers=headers)
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert "'=SUM" in exported.text
    assert "Test Tower" in exported.text

    tasks = client.get("/api/reports/tasks.csv", headers=headers)
    assert tasks.status_code == 200

    overview = client.get("/api/reports/overview", headers=headers).json()
    assert len(overview["available_exports"]) == 6


def test_audit_activity_is_tenant_scoped(client):
    _, headers_a = register(client, "Alpha", "owner@alpha.com")
    _, headers_b = register(client, "Beta", "owner@beta.com")
    create_project(client, headers_a, "ALP-1", "Alpha Project")

    activity_a = client.get("/api/dashboard/activity", headers=headers_a).json()["items"]
    activity_b = client.get("/api/dashboard/activity", headers=headers_b).json()["items"]
    assert any(item["entity_type"] == "project" for item in activity_a)
    assert not any(item["entity_type"] == "project" for item in activity_b)
