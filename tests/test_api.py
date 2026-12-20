from fastapi.testclient import TestClient

from invoice_agent.api import create_app


def test_submit_review_and_audit(store, erp, sample, monkeypatch):
    monkeypatch.setenv("INVOICE_AGENT_MODE", "rules")
    api = TestClient(create_app(store, erp))

    assert api.get("/health").json()["mode"] == "rules"
    assert len(api.get("/samples").json()) == 6

    r = api.post("/invoices", files={"file": ("02_math_error.txt", sample("02_math_error.txt"))})
    assert r.status_code == 200 and r.json()["decision"]["status"] == "needs_review"
    invoice_id = r.json()["id"]

    assert [x["id"] for x in api.get("/approvals").json()] == [invoice_id]

    ok = api.post(f"/approvals/{invoice_id}", json={"action": "reject", "reviewer": "gokul", "note": "bad math"})
    assert ok.json()["review_status"] == "rejected"
    again = api.post(f"/approvals/{invoice_id}", json={"action": "approve", "reviewer": "gokul"})
    assert again.status_code == 409

    actions = [(e["actor"], e["action"]) for e in api.get("/audit", params={"invoice_id": invoice_id}).json()]
    assert actions == [("rules", "processed"), ("human:gokul", "reject")]


def test_unreadable_invoice_returns_422(store, erp, monkeypatch):
    monkeypatch.setenv("INVOICE_AGENT_MODE", "rules")
    api = TestClient(create_app(store, erp))
    r = api.post("/invoices/text", json={"text": "hello"})
    assert r.status_code == 422


def test_erp_is_reachable_over_rest(store, erp):
    api = TestClient(create_app(store, erp))
    assert api.get("/erp/purchase-orders/PO-4501").json()["remaining"] == "3000.00"
    assert api.get("/erp/purchase-orders/PO-0000").status_code == 404
