from types import SimpleNamespace

import pytest

from invoice_agent import agent as agent_mod
from invoice_agent.pipeline import process_document

EXPECTED = {
    "01_clean.txt": ("auto_approved", set()),
    "02_math_error.txt": ("needs_review", {"line_item_math"}),
    "03_duplicate.txt": ("needs_review", {"duplicate"}),
    "04_unknown_vendor.txt": ("needs_review", {"vendor_master"}),
    "05_po_over_budget.txt": ("needs_review", {"purchase_order"}),
    "06_blocked_vendor.txt": ("needs_review", {"vendor_master", "purchase_order"}),
}


def test_all_samples_route_correctly_in_rules_mode(store, erp, sample):
    for name, (status, failed) in EXPECTED.items():
        r = process_document(sample(name), name, store, erp, use_llm=False)
        assert r.decision.status == status, name
        assert {c.name for c in r.checks if not c.passed} == failed, name
    assert [r.source for r in store.list("pending")] == list(EXPECTED)[1:]


# --- Agent loop with a scripted Claude client --------------------------------


def tool_use(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def reply(*blocks, stop="tool_use"):
    return SimpleNamespace(stop_reason=stop, content=list(blocks))


class FakeClaude:
    """Returns scripted responses and records what the agent sent."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})  # snapshot
        return self.responses.pop(0)


@pytest.fixture
def fake_claude(monkeypatch):
    def install(responses):
        fake = FakeClaude(responses)
        monkeypatch.setattr(agent_mod, "client", lambda: fake)
        monkeypatch.setattr("invoice_agent.pipeline.extract", _rules_extract)
        return fake

    return install


def _rules_extract(data, filename, use_llm):
    from invoice_agent.extract import extract_with_rules

    return extract_with_rules(data.decode())


def decide(decision, summary="summary"):
    return tool_use("t9", "submit_decision", {"decision": decision, "reasons": ["r"], "summary": summary})


def test_agent_investigates_then_approves_clean_invoice(store, erp, sample, fake_claude):
    fake = fake_claude([
        reply(tool_use("t1", "get_validation_results", {}), tool_use("t2", "lookup_vendor", {"name": "Acme"})),
        reply(decide("auto_approve", "Safe to pay.")),
    ])
    r = process_document(sample("01_clean.txt"), "01_clean.txt", store, erp, use_llm=True)
    assert r.decision.status == "auto_approved" and r.decision.decided_by == "agent"
    assert [s.tool for s in r.agent_trace] == ["get_validation_results", "lookup_vendor", "submit_decision"]
    # both tool results go back in a single user message
    results = fake.requests[1]["messages"][-1]["content"]
    assert [x["tool_use_id"] for x in results] == ["t1", "t2"]


def test_guardrail_overrides_agent_approval_of_bad_invoice(store, erp, sample, fake_claude):
    fake_claude([reply(decide("auto_approve"))])
    r = process_document(sample("02_math_error.txt"), "02_math_error.txt", store, erp, use_llm=True)
    assert r.decision.status == "needs_review"
    assert r.decision.guardrail_override
    assert any(e["actor"] == "guardrail" for e in store.audit(r.id))


def test_agent_can_escalate_a_clean_invoice(store, erp, sample, fake_claude):
    fake_claude([reply(decide("route_to_human", "Unusual quantity."))])
    r = process_document(sample("01_clean.txt"), "01_clean.txt", store, erp, use_llm=True)
    assert r.decision.status == "needs_review" and not r.decision.guardrail_override


def test_refusal_falls_back_to_rules(store, erp, sample, fake_claude):
    fake_claude([reply(stop="refusal")])
    r = process_document(sample("01_clean.txt"), "01_clean.txt", store, erp, use_llm=True)
    assert r.decision.decided_by == "rules" and r.decision.status == "auto_approved"


def test_tool_errors_are_returned_to_the_model(store, erp, sample, fake_claude):
    fake = fake_claude([
        reply(tool_use("t1", "lookup_vendor", {})),  # missing argument
        reply(decide("route_to_human")),
    ])
    process_document(sample("01_clean.txt"), "01_clean.txt", store, erp, use_llm=True)
    [result] = fake.requests[1]["messages"][-1]["content"]
    assert result["is_error"] is True
