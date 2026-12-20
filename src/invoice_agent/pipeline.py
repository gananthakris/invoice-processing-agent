"""End-to-end processing: extract -> check -> agent review -> guardrail -> store."""

from __future__ import annotations

import mimetypes
import os
from datetime import datetime

from .agent import AgentTools, run_review_agent
from .duplicates import check_duplicates
from .erp import ErpClient, erp_checks
from .extract import extract
from .llm import llm_available
from .models import AppSettings, Check, Decision, Invoice, ProcessingResult
from .store import Store
from .validation import validate_invoice

LLM_DAILY_LIMIT = int(os.environ.get("LLM_DAILY_LIMIT", "200"))


def next_step(check: Check, invoice: Invoice) -> str:
    """What an AP clerk should do about a failed check, in plain English."""
    vendor = invoice.vendor_name
    d = check.detail
    if check.name in ("line_item_math", "subtotal", "tax", "grand_total"):
        return f"Ask {vendor} for a corrected invoice."
    if check.name == "duplicate":
        if check.severity == "warning":
            return f"Confirm with {vendor} that this is a separate charge before paying."
        return "Reject as a duplicate unless the vendor confirms it is a separate charge."
    if check.name == "vendor_master":
        if "not in the vendor master" in d:
            return "Send the vendor to onboarding (W-9, bank details) before paying."
        return "Hold until the vendor record is reactivated."
    if check.name == "purchase_order":
        if "No PO" in d:
            return "Ask the requester to raise a PO, or get manager sign-off for a non-PO spend."
        if any(k in d for k in ("belongs to", "does not exist", "is closed", "is cancelled")):
            return f"Confirm the correct PO with the buyer and ask {vendor} to reissue if needed."
        return "Ask the buyer for a PO change order, or approve the overage."
    if check.name == "dates":
        return f"Check the invoice and due dates with {vendor}."
    return "Review manually."


def rules_decision(checks: list[Check], invoice: Invoice, settings: AppSettings) -> Decision:
    failed = [c for c in checks if not c.passed]
    reasons = [f"{c.name}: {c.detail}" for c in failed]
    over_limit = invoice.total > settings.auto_approve_limit
    if over_limit:
        reasons.append(f"amount: {invoice.total} is above the {settings.auto_approve_limit} auto-approval limit")

    if not reasons:
        return Decision(
            status="auto_approved",
            reasons=[],
            summary="All checks passed: math, duplicates, active vendor and PO balance. Approved for payment.",
            decided_by="rules",
        )

    steps = list(dict.fromkeys(next_step(c, invoice) for c in failed))
    if over_limit and not failed:
        steps.append("Clean invoice above the auto-approval limit: needs a human sign-off.")
    issues = ", ".join(c.name.replace("_", " ") for c in failed) or "amount over limit"
    return Decision(
        status="needs_review",
        reasons=reasons,
        summary=f"Needs review ({issues}). " + " ".join(steps),
        decided_by="rules",
    )


def apply_guardrail(agent: Decision | None, rules: Decision) -> Decision:
    """The agent may escalate, never relax. Failed checks always reach a human."""
    if agent is None:
        rules.summary += " (AI review unavailable; routed by rules.)"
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


def policy_text(s: AppSettings) -> str:
    return (
        f"auto-approve clean invoices up to {s.auto_approve_limit}; a PO is required above "
        f"{s.po_required_above}; possible duplicates are same vendor and amount within "
        f"{s.duplicate_window_days} days."
    )


def process_document(
    data: bytes,
    filename: str,
    store: Store,
    erp: ErpClient,
    use_llm: bool | None = None,
    received_at: datetime | None = None,
) -> ProcessingResult:
    use_llm = llm_available() if use_llm is None else use_llm
    if use_llm and store.llm_calls_today() >= LLM_DAILY_LIMIT:
        use_llm = False  # daily AI budget spent: keep working in rules mode
    if use_llm:
        store.record_llm_call()

    settings = store.get_settings()
    invoice = Invoice.from_extracted(extract(data, filename, use_llm))

    validation = validate_invoice(invoice, tolerance=settings.amount_tolerance)
    duplicates = check_duplicates(
        invoice, store.prior_invoices(invoice.vendor_name), settings.duplicate_window_days
    )
    erp_results, vendor_id = erp_checks(invoice, erp, settings.po_required_above)
    checks = validation + duplicates + erp_results
    rules = rules_decision(checks, invoice, settings)

    trace = []
    if use_llm:
        tools = AgentTools(validation, duplicates, erp.lookup_vendor, erp.lookup_po)
        agent, trace = run_review_agent(invoice, tools, policy_text(settings))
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
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return store.save(result, document=(filename, media_type, data), received_at=received_at)
