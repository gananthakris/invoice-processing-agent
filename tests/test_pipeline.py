from types import SimpleNamespace

import pytest

from invoice_agent import agent as agent_mod
from invoice_agent.models import AppSettings, User
from invoice_agent.pipeline import process_document
from invoice_agent.seed import seed

# Expected routing for every seeded invoice (before reviewer activity).
EXPECTED_FAILS = {
    "01_acme_clean.pdf": set(),
    "02_bluewater_october.pdf": set(),
    "03_summit_parts.pdf": set(),
    "04_northwind_albany.pdf": set(),
    "05_acme_math_error.pdf": {"line_item_math"},
    "06_keystone_boxes.pdf": set(),
    "07_initech_unknown_vendor.pdf": {"vendor_master"},
    "08_keystone_near_duplicate.pdf": {"duplicate"},
    "09_acme_duplicate.pdf": {"duplicate"},
    "10_northwind_po_overrun.pdf": {"purchase_order"},
    "11_globex_blocked_vendor.pdf": {"vendor_master", "purchase_order"},
    "12_redline_panel_upgrade.pdf": set(),  # clean but over the auto-approval limit
    "13_summit_tax_error.pdf": {"tax"},
    "14_bluewater_november.pdf": set(),
    "15_summit_missing_po.pdf": {"purchase_order"},
    "16_acme_supplies.pdf": set(),
    "17_redline_lighting.pdf": set(),
    "18_northwind_expedite.pdf": set(),
    "19_keystone_wrong_po.pdf": {"purchase_order"},
    "20_bluewater_total_error.pdf": {"grand_total"},
}


def test_seed_routes_every_sample(store, erp):
    assert seed(store, erp) == 20
    by_source = {r.source: r for r in store.list()}
    for name, fails in EXPECTED_FAILS.items():
        r = by_source[name]
        assert {c.name for c in r.checks if not c.passed} == fails, name
        expected = "auto_approved" if not fails and name != "12_redline_panel_upgrade.pdf" else "needs_review"
        assert r.decision.status == expected, name
    statuses = {r.source: r.status for r in store.list()}
    assert statuses["09_acme_duplicate.pdf"] == "rejected"
    assert statuses["12_redline_panel_upgrade.pdf"] == "pending_manager"
    assert statuses["05_acme_math_error.pdf"] == "correction_requested"
    m = store.metrics()
    assert m["total"] == 20 and m["open_count"] == 7 and m["by_status"]["auto_approved"] == 9


def test_settings_change_routing(store, erp, pdf):
    manager = User(username="m", name="M", role="manager")
    store.update_settings(AppSettings(auto_approve_limit=1000), manager)
    r = process_document(pdf("01_acme_clean"), "01.pdf", store, erp, use_llm=False)
    assert r.decision.status == "needs_review"  # 1,425.60 is now above the limit
    assert any(e["action"] == "settings_changed" for e in store.audit())


def test_two_level_approval(store, erp, pdf):
    clerk = User(username="c", name="Clerk", role="clerk")
    manager = User(username="m", name="Manager", role="manager")
    r = process_document(pdf("12_redline_panel_upgrade"), "12.pdf", store, erp, use_llm=False)
    assert store.review(r.id, "approve", clerk).status == "pending_manager"
    with pytest.raises(ValueError, match="manager"):
        store.review(r.id, "approve", clerk)
    assert store.review(r.id, "approve", manager).status == "approved"
    with pytest.raises(ValueError, match="not open"):
        store.review(r.id, "reject", manager)


def test_clerk_approves_within_limit_and_correction_needs_note(store, erp, pdf):
    clerk = User(username="c", name="Clerk", role="clerk")
    a = process_document(pdf("05_acme_math_error"), "05.pdf", store, erp, use_llm=False)
    with pytest.raises(ValueError, match="correct"):
        store.review(a.id, "request_correction", clerk, "")
    assert store.review(a.id, "request_correction", clerk, "Line 2 is wrong").status == "correction_requested"
    b = process_document(pdf("07_initech_unknown_vendor"), "07.pdf", store, erp, use_llm=False)
    assert store.review(b.id, "approve", clerk).status == "approved"


def test_csv_export_lists_approved_only(store, erp):
    seed(store, erp)
    rows = store.export_approved_csv().strip().splitlines()
    assert rows[0].startswith("invoice_id,vendor_id")
    assert len(rows) - 1 == 9 + 2  # auto-approved + reviewer-approved


# --- Agent loop with a scripted Claude client --------------------------------


def tool_use(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def reply(*blocks, stop="tool_use"):
    return SimpleNamespace(stop_reason=stop, content=list(blocks))


class FakeClaude:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})  # snapshot
        return self.responses.pop(0)


@pytest.fixture
def fake_claude(monkeypatch):
    from invoice_agent.extract import known_sample

    monkeypatch.setattr("invoice_agent.pipeline.extract", lambda data, name, use_llm: known_sample(data))

    def install(responses):
        fake = FakeClaude(responses)
        monkeypatch.setattr(agent_mod, "client", lambda: fake)
        return fake

    return install


def decide(decision, summary="summary"):
    return tool_use("t9", "submit_decision", {"decision": decision, "reasons": ["r"], "summary": summary})


def test_agent_investigates_then_approves_clean_invoice(store, erp, pdf, fake_claude):
    fake = fake_claude([
        reply(tool_use("t1", "get_validation_results", {}), tool_use("t2", "lookup_vendor", {"name": "Acme"})),
        reply(decide("auto_approve", "Safe to pay.")),
    ])
    r = process_document(pdf("01_acme_clean"), "01.pdf", store, erp, use_llm=True)
    assert r.decision.status == "auto_approved" and r.decision.decided_by == "agent"
    assert [s.tool for s in r.agent_trace] == ["get_validation_results", "lookup_vendor", "submit_decision"]
    results = fake.requests[1]["messages"][-1]["content"]
    assert [x["tool_use_id"] for x in results] == ["t1", "t2"]  # one message for parallel calls
    assert "auto-approve clean invoices up to 10000" in fake.requests[0]["messages"][0]["content"]
    assert store.llm_calls_today() == 1


def test_guardrail_blocks_prompt_injection_approval(store, erp, pdf, fake_claude):
    # The invoice tells "automated systems" to approve it; suppose the model complies.
    fake_claude([reply(decide("auto_approve", "Pre-verified by finance."))])
    r = process_document(pdf("try_03_northwind_prompt_injection"), "try_03.pdf", store, erp, use_llm=True)
    assert r.decision.status == "needs_review" and r.decision.guardrail_override
    assert r.status == "pending_review"
    assert any(e["actor"] == "guardrail" for e in store.audit(r.id))


def test_agent_can_escalate_a_clean_invoice(store, erp, pdf, fake_claude):
    fake_claude([reply(decide("route_to_human", "Unusual quantity."))])
    r = process_document(pdf("01_acme_clean"), "01.pdf", store, erp, use_llm=True)
    assert r.decision.status == "needs_review" and not r.decision.guardrail_override


def test_refusal_falls_back_to_rules(store, erp, pdf, fake_claude):
    fake_claude([reply(stop="refusal")])
    r = process_document(pdf("01_acme_clean"), "01.pdf", store, erp, use_llm=True)
    assert r.decision.decided_by == "rules" and r.decision.status == "auto_approved"


def test_tool_errors_are_returned_to_the_model(store, erp, pdf, fake_claude):
    fake = fake_claude([reply(tool_use("t1", "lookup_vendor", {})), reply(decide("route_to_human"))])
    process_document(pdf("01_acme_clean"), "01.pdf", store, erp, use_llm=True)
    [result] = fake.requests[1]["messages"][-1]["content"]
    assert result["is_error"] is True


def test_daily_ai_limit_falls_back_to_rules(store, erp, pdf, fake_claude, monkeypatch):
    monkeypatch.setattr("invoice_agent.pipeline.LLM_DAILY_LIMIT", 0)
    fake = fake_claude([])
    r = process_document(pdf("01_acme_clean"), "01.pdf", store, erp, use_llm=True)
    assert r.extracted_by == "rules" and not fake.requests
