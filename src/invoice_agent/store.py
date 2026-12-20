"""SQLite persistence: processed invoices, the approval queue and an audit log."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from .duplicates import PriorInvoice, invoice_number_key, vendor_key
from .models import ProcessingResult

DEFAULT_DB = os.environ.get("INVOICE_DB", "data/invoices.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_key TEXT NOT NULL,
    number_key TEXT NOT NULL,
    invoice_number TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    total TEXT NOT NULL,
    review_status TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_vendor ON invoices(vendor_key);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path = DEFAULT_DB):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # -- reads --------------------------------------------------------------

    def prior_invoices(self, vendor_name: str) -> list[PriorInvoice]:
        rows = self.db.execute(
            "SELECT * FROM invoices WHERE vendor_key = ?", (vendor_key(vendor_name),)
        ).fetchall()
        return [
            PriorInvoice(
                id=r["id"],
                vendor_key=r["vendor_key"],
                number_key=r["number_key"],
                invoice_number=r["invoice_number"],
                invoice_date=date.fromisoformat(r["invoice_date"]),
                total=Decimal(r["total"]),
                review_status=r["review_status"],
            )
            for r in rows
        ]

    def get(self, invoice_id: int) -> ProcessingResult | None:
        r = self.db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        return self._row(r) if r else None

    def list(self, review_status: str | None = None) -> list[ProcessingResult]:
        q, args = "SELECT * FROM invoices", ()
        if review_status:
            q, args = q + " WHERE review_status = ?", (review_status,)
        return [self._row(r) for r in self.db.execute(q + " ORDER BY id", args)]

    def audit(self, invoice_id: int | None = None) -> list[dict]:
        q, args = "SELECT * FROM audit_log", ()
        if invoice_id is not None:
            q, args = q + " WHERE invoice_id = ?", (invoice_id,)
        return [dict(r) for r in self.db.execute(q + " ORDER BY id", args)]

    # -- writes -------------------------------------------------------------

    def save(self, result: ProcessingResult) -> ProcessingResult:
        inv = result.invoice
        result.review_status = (
            "auto_approved" if result.decision.status == "auto_approved" else "pending"
        )
        result.created_at = datetime.now(timezone.utc)
        with self.db:
            cur = self.db.execute(
                "INSERT INTO invoices (vendor_key, number_key, invoice_number, invoice_date, total,"
                " review_status, result_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    vendor_key(inv.vendor_name),
                    invoice_number_key(inv.invoice_number),
                    inv.invoice_number,
                    inv.invoice_date.isoformat(),
                    str(inv.total),
                    result.review_status,
                    "{}",
                    _now(),
                ),
            )
            result.id = cur.lastrowid
            self.db.execute(
                "UPDATE invoices SET result_json = ? WHERE id = ?",
                (result.model_dump_json(), result.id),
            )
            self._log(result.id, result.decision.decided_by, "processed", result.decision.status)
            if result.decision.guardrail_override:
                self._log(result.id, "guardrail", "override", "agent approval overridden by failed checks")
        return result

    def review(self, invoice_id: int, action: str, reviewer: str, note: str = "") -> ProcessingResult:
        if action not in ("approve", "reject"):
            raise ValueError("action must be 'approve' or 'reject'")
        result = self.get(invoice_id)
        if result is None:
            raise KeyError(invoice_id)
        if result.review_status != "pending":
            raise ValueError(f"invoice {invoice_id} is {result.review_status}, not pending")
        result.review_status = "approved" if action == "approve" else "rejected"
        with self.db:
            self.db.execute(
                "UPDATE invoices SET review_status = ?, result_json = ? WHERE id = ?",
                (result.review_status, result.model_dump_json(), invoice_id),
            )
            self._log(invoice_id, f"human:{reviewer}", action, note)
        return result

    def _log(self, invoice_id: int | None, actor: str, action: str, detail: str = "") -> None:
        self.db.execute(
            "INSERT INTO audit_log (invoice_id, at, actor, action, detail) VALUES (?,?,?,?,?)",
            (invoice_id, _now(), actor, action, detail),
        )

    @staticmethod
    def _row(r: sqlite3.Row) -> ProcessingResult:
        result = ProcessingResult.model_validate(json.loads(r["result_json"]))
        result.review_status = r["review_status"]
        return result
