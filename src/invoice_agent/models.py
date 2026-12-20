"""Pydantic models shared by every stage of the pipeline."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

CENT = Decimal("0.01")


def quantity(value: float) -> Decimal:
    """20.0 -> 20, 2.5 -> 2.5 (keeps line math readable)."""
    q = Decimal(str(value))
    return q.quantize(Decimal(1)) if q == q.to_integral_value() else q


def money(value: float | str | Decimal) -> Decimal:
    """Convert a number to a two-decimal Decimal without float drift."""
    return Decimal(str(value)).quantize(CENT)


# --- Extraction schema -------------------------------------------------------
# Kept JSON-friendly (floats and ISO date strings) so it can be used directly as
# a structured-output schema. It is converted to the strict Invoice model below.


class ExtractedLineItem(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float


class ExtractedInvoice(BaseModel):
    vendor_name: str
    invoice_number: str
    invoice_date: str = Field(description="ISO date, YYYY-MM-DD")
    due_date: str | None = Field(default=None, description="ISO date, YYYY-MM-DD")
    po_number: str | None = None
    currency: str = "USD"
    line_items: list[ExtractedLineItem]
    subtotal: float
    tax_rate_percent: float | None = Field(default=None, description="e.g. 8 for 8%")
    tax: float
    total: float


# --- Validated invoice -------------------------------------------------------


class LineItem(BaseModel):
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class Invoice(BaseModel):
    vendor_name: str
    invoice_number: str
    invoice_date: date
    due_date: date | None = None
    po_number: str | None = None
    currency: str = "USD"
    line_items: list[LineItem]
    subtotal: Decimal
    tax_rate: Decimal | None = None  # fraction, 0.08 for 8%
    tax: Decimal
    total: Decimal

    @classmethod
    def from_extracted(cls, e: ExtractedInvoice) -> Invoice:
        return cls(
            vendor_name=e.vendor_name.strip(),
            invoice_number=e.invoice_number.strip(),
            invoice_date=date.fromisoformat(e.invoice_date),
            due_date=date.fromisoformat(e.due_date) if e.due_date else None,
            po_number=(e.po_number or "").strip() or None,
            currency=e.currency.upper(),
            line_items=[
                LineItem(
                    description=li.description,
                    quantity=quantity(li.quantity),
                    unit_price=money(li.unit_price),
                    amount=money(li.amount),
                )
                for li in e.line_items
            ],
            subtotal=money(e.subtotal),
            tax_rate=(
                Decimal(str(e.tax_rate_percent)) / 100
                if e.tax_rate_percent is not None
                else None
            ),
            tax=money(e.tax),
            total=money(e.total),
        )


# --- Checks and decisions ----------------------------------------------------


class Check(BaseModel):
    name: str
    passed: bool
    severity: Literal["error", "warning"] = "error"
    detail: str


DecisionStatus = Literal["auto_approved", "needs_review"]


class Decision(BaseModel):
    status: DecisionStatus
    reasons: list[str]
    summary: str
    decided_by: Literal["agent", "rules"]
    guardrail_override: bool = False


class TraceStep(BaseModel):
    tool: str
    input: dict
    output: str


class ProcessingResult(BaseModel):
    id: int | None = None
    source: str
    extracted_by: Literal["llm", "rules"]
    vendor_id: str | None = None
    invoice: Invoice
    checks: list[Check]
    decision: Decision
    agent_trace: list[TraceStep] = []
    review_status: Literal["approved", "rejected", "pending", "auto_approved"] = "pending"
    created_at: datetime | None = None
