"""Deterministic financial checks. These run before, and regardless of, the LLM."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from .models import CENT, Check, Invoice

def validate_invoice(inv: Invoice, today: date | None = None, tolerance: Decimal = CENT) -> list[Check]:
    today = today or date.today()

    def _close(a: Decimal, b: Decimal) -> bool:
        return abs(a - b) <= tolerance

    checks: list[Check] = []

    bad_lines = [
        f"line {i} '{li.description}': {li.quantity} x {li.unit_price} = "
        f"{(li.quantity * li.unit_price).quantize(CENT)}, invoice says {li.amount}"
        for i, li in enumerate(inv.line_items, start=1)
        if not _close((li.quantity * li.unit_price).quantize(CENT), li.amount)
    ]
    checks.append(
        Check(
            name="line_item_math",
            passed=not bad_lines,
            detail="; ".join(bad_lines) or "Every line amount equals quantity x unit price.",
        )
    )

    line_sum = sum((li.amount for li in inv.line_items), Decimal("0"))
    checks.append(
        Check(
            name="subtotal",
            passed=_close(line_sum, inv.subtotal),
            detail=f"Line items sum to {line_sum}, subtotal is {inv.subtotal}.",
        )
    )

    if inv.tax_rate is not None:
        expected_tax = (inv.subtotal * inv.tax_rate).quantize(CENT)
        checks.append(
            Check(
                name="tax",
                passed=_close(expected_tax, inv.tax),
                detail=f"{(inv.tax_rate * 100).normalize():f}% of {inv.subtotal} is {expected_tax}, invoice says {inv.tax}.",
            )
        )

    expected_total = inv.subtotal + inv.tax
    checks.append(
        Check(
            name="grand_total",
            passed=_close(expected_total, inv.total),
            detail=f"Subtotal + tax = {expected_total}, total is {inv.total}.",
        )
    )

    date_problems = []
    if inv.invoice_date > today:
        date_problems.append(f"invoice date {inv.invoice_date} is in the future")
    if inv.due_date and inv.due_date < inv.invoice_date:
        date_problems.append(f"due date {inv.due_date} is before invoice date {inv.invoice_date}")
    checks.append(
        Check(
            name="dates",
            passed=not date_problems,
            detail="; ".join(date_problems) or "Invoice and due dates are consistent.",
        )
    )

    if not inv.line_items:
        checks.append(Check(name="line_items_present", passed=False, detail="No line items found."))

    return checks
