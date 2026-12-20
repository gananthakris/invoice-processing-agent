import pytest
from fastapi.testclient import TestClient

from invoice_agent.api import create_app
from conftest import SAMPLES


@pytest.fixture
def client(store, erp, monkeypatch):
    monkeypatch.setenv("INVOICE_AGENT_MODE", "rules")
    return TestClient(create_app(store, erp, demo=True))


def login(c, username):
    r = c.post("/api/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200
    return r.json()


def test_requires_login(client):
    assert client.get("/api/invoices").status_code == 401
    assert client.post("/api/auth/login", json={"username": "alex.chen", "password": "nope"}).status_code == 401
    cfg = client.get("/api/config").json()
    assert cfg["demo"] and not cfg["ai_enabled"] and len(cfg["demo_users"]) == 2


def test_dashboard_and_lists(client):
    login(client, "alex.chen")
    m = client.get("/api/metrics").json()
    assert m["total"] == 20 and m["open_count"] == 7
    assert len(client.get("/api/invoices", params={"status": "open"}).json()) == 7
    assert client.get("/api/invoices", params={"status": "bogus"}).status_code == 400
    assert len(client.get("/api/erp/vendors").json()) == 7
    assert client.get("/api/export/approved.csv").text.startswith("invoice_id")


def test_document_and_preview(client):
    login(client, "alex.chen")
    doc = client.get("/api/invoices/1/document")
    assert doc.headers["content-type"] == "application/pdf" and doc.content.startswith(b"%PDF")
    png = client.get("/api/invoices/1/preview.png")
    assert png.headers["content-type"] == "image/png" and png.content.startswith(b"\x89PNG")


def test_upload_try_sample_and_review_flow(client):
    login(client, "alex.chen")
    data = (SAMPLES / "try" / "try_02_keystone_math_error.pdf").read_bytes()
    r = client.post("/api/invoices", files={"file": ("try_02.pdf", data, "application/pdf")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pending_review"
    assert {c["name"] for c in body["checks"] if not c["passed"]} == {"line_item_math"}

    rv = client.post(f"/api/approvals/{body['id']}", json={"action": "reject", "note": "Wrong line total"})
    assert rv.json()["status"] == "rejected"
    assert client.post(f"/api/approvals/{body['id']}", json={"action": "approve"}).status_code == 409
    actions = [a["action"] for a in client.get(f"/api/invoices/{body['id']}/audit").json()]
    assert actions == ["received", "pending_review", "rejected"]


def test_reupload_is_caught_as_duplicate(client):
    login(client, "alex.chen")
    data = (SAMPLES / "pdf" / "03_summit_parts.pdf").read_bytes()
    body = client.post("/api/invoices", files={"file": ("again.pdf", data, "application/pdf")}).json()
    dup = next(c for c in body["checks"] if c["name"] == "duplicate")
    assert not dup["passed"] and dup["severity"] == "error"


def test_upload_rejects_bad_files(client):
    login(client, "alex.chen")
    assert client.post("/api/invoices", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    assert client.post("/api/invoices", files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 422


def test_settings_and_reset_are_manager_only(client):
    login(client, "alex.chen")
    s = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**s, "auto_approve_limit": "500"}).status_code == 403
    assert client.post("/api/demo/reset").status_code == 403

    client.post("/api/auth/logout")
    login(client, "priya.shah")
    assert client.put("/api/settings", json={**s, "auto_approve_limit": "500"}).json()["auto_approve_limit"] == "500"
    assert client.put("/api/settings", json={**s, "duplicate_window_days": -1}).status_code == 422
    assert client.post("/api/demo/reset").json() == {"invoices": 20}
    assert client.get("/api/settings").json()["auto_approve_limit"] == "10000"


def test_manager_gives_final_approval(client):
    login(client, "alex.chen")
    pending = client.get("/api/invoices", params={"status": "pending_manager"}).json()
    [inv] = pending
    assert client.post(f"/api/approvals/{inv['id']}", json={"action": "approve"}).status_code == 409
    client.post("/api/auth/logout")
    login(client, "priya.shah")
    assert client.post(f"/api/approvals/{inv['id']}", json={"action": "approve"}).json()["status"] == "approved"


def test_mock_erp_is_a_rest_service(client):
    assert client.get("/erp/purchase-orders/PO-4501").json()["remaining"] == "3000.00"
    assert client.get("/erp/purchase-orders/PO-0000").status_code == 404
