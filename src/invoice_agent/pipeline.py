"""End-to-end processing: extract -> check -> agent review -> guardrail -> store."""

from __future__ import annotations

from .agent import AgentTools, run_review_agent
from .duplicates import check_duplicates
from .erp import ErpClient, erp_checks
from .extract import extract
from .llm import llm_available
from .models import Check, Decision, Invoice, ProcessingResult
from .store import Store
from .validation import validate_invoice

APPROVAL_LIMIT = 10_000  # anything above this always gets a human


def rules_decision(checks: list[Check], invoice: Invoice) -> Decision:
    failed = [c for c in checks if not c.passed]
    reasons = [f"{c.name}: {c.detail}" for c in failed]
    if invoice.total > APPROVAL_LIMIT:
        reasons.append(f"amount: {invoice.total} is above the {APPROVAL_LIMIT} auto-approval limit")
    if reasons:
        names = ", ".join(c.name for c in failed) or "amount"
        return Decision(
            status="needs_review",
            reasons=reasons,
            summary=f"Routed to AP review. Failed: {names}.",
            decided_by="rules",
        )
    return Decision(
        status="auto_approved",
        reasons=[],
        summary="All checks passed: math, duplicates, active vendor and PO balance.",
        decided_by="rules",
    )


def apply_guardrail(agent: Decision | None, rules: Decision) -> Decision:
    """The agent may escalate, never relax. Failed checks always reach a human."""
    if agent is None:
        rules.summary += " (Agent unavailable; decided by rules.)"
        return rules
    if rules.status == "needs_review" and agent.status == "auto_approved":
        return Decision(
            status="needs_review",
            reasons=rules.reasons + agent.reasons,
            summary=agent.summary,
            decided_by="agent",
            guardrail_override=True,
        )
    if rules.status == "needs_review":
        agent.reasons = rules.reasons + [r for r in agent.reasons if r not in rules.reasons]
    return agent


def process_document(
    data: bytes,
    filename: str,
    store: Store,
    erp: ErpClient,
    use_llm: bool | None = None,
) -> ProcessingResult:
    use_llm = llm_available() if use_llm is None else use_llm

    invoice = Invoice.from_extracted(extract(data, filename, use_llm))

    validation = validate_invoice(invoice)
    duplicates = check_duplicates(invoice, store.prior_invoices(invoice.vendor_name))
    erp_results, vendor_id = erp_checks(invoice, erp)
    checks = validation + duplicates + erp_results
    rules = rules_decision(checks, invoice)

    trace = []
    if use_llm:
        tools = AgentTools(validation, duplicates, erp.lookup_vendor, erp.lookup_po)
        agent, trace = run_review_agent(invoice, tools)
        decision = apply_guardrail(agent, rules)
    else:
        decision = rules

    result = ProcessingResult(
        source=filename,
        extracted_by="llm" if use_llm else "rules",
        vendor_id=vendor_id,
        invoice=invoice,
        checks=checks,
        decision=decision,
        agent_trace=trace,
    )
    return store.save(result)
