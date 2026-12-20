"""Duplicate detection: exact matches on normalized keys, and near matches."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .models import Check, Invoice

_SUFFIXES = {"inc", "llc", "ltd", "co", "corp", "corporation", "company", "group", "the"}


def vendor_key(name: str) -> str:
    """'ACME Office Supplies, Inc.' -> 'acme office supplies'."""
    words = re.findall(r"[a-z0-9]+", name.lower())
    return " ".join(w for w in words if w not in _SUFFIXES)


def invoice_number_key(number: str) -> str:
    """Normalize so 'INV-2026-0142' and 'inv 2026 142' compare equal."""
    tokens = re.findall(r"[A-Za-z]+|\d+", number)
    return "-".join(str(int(t)) if t.isdigit() else t.upper() for t in tokens)


@dataclass
class PriorInvoice:
    id: int
    vendor_key: str
    number_key: str
    invoice_number: str
    invoice_date: date
    total: Decimal
    review_status: str


NEAR_MATCH_DAYS = 7


def check_duplicates(inv: Invoice, prior: list[PriorInvoice]) -> list[Check]:
    vk, nk = vendor_key(inv.vendor_name), invoice_number_key(inv.invoice_number)
    candidates = [p for p in prior if p.vendor_key == vk and p.review_status != "rejected"]

    exact = [p for p in candidates if p.number_key == nk]
    if exact:
        p = exact[0]
        return [
            Check(
                name="duplicate",
                passed=False,
                detail=(
                    f"Same vendor and invoice number as invoice #{p.id} "
                    f"('{p.invoice_number}', {p.invoice_date}, {p.total}, {p.review_status})."
                ),
            )
        ]

    near = [
        p
        for p in candidates
        if p.total == inv.total and abs((p.invoice_date - inv.invoice_date).days) <= NEAR_MATCH_DAYS
    ]
    if near:
        p = near[0]
        return [
            Check(
                name="duplicate",
                passed=False,
                severity="warning",
                detail=(
                    f"Possible duplicate of invoice #{p.id} ('{p.invoice_number}'): same vendor and "
                    f"amount {p.total} within {NEAR_MATCH_DAYS} days, different invoice number."
                ),
            )
        ]

    return [Check(name="duplicate", passed=True, detail="No matching invoice from this vendor.")]
