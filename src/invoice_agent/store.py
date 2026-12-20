"""SQLite persistence: invoices, source documents, users, settings, approvals and the audit log."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import secrets
import sqlite3
import threading
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .duplicates import PriorInvoice, invoice_number_key, vendor_key
from .models import OPEN_STATUSES, AppSettings, ProcessingResult, User

DEFAULT_DB = "data/invoices.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_key TEXT NOT NULL,
    number_key TEXT NOT NULL,
    invoice_number TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    total TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL,
    received_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_vendor ON invoices(vendor_key);
CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status);
CREATE TABLE IF NOT EXISTS documents (
    invoice_id INTEGER PRIMARY KEY REFERENCES invoices(id),
    filename TEXT NOT NULL,
    media_type TEXT NOT NULL,
    content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_usage (
    day TEXT PRIMARY KEY,
    calls INTEGER NOT NULL
);
"""


class WorkflowError(ValueError):
    """An action that the invoice's current status or the user's role does not allow."""


def _iso(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    salt, _ = stored.split("$", 1)
    return secrets.compare_digest(hash_password(password, salt), stored)


class Store:
    def __init__(self, path: str | Path | None = None):
        path = path or os.environ.get("INVOICE_DB", DEFAULT_DB)
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()  # one writer at a time across API worker threads

    # -- invoices -------------------------------------------------------------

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
                status=r["status"],
            )
            for r in rows
        ]

    def get(self, invoice_id: int) -> ProcessingResult | None:
        r = self.db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        return self._row(r) if r else None

    def list(self, statuses: tuple[str, ...] | None = None) -> list[ProcessingResult]:
        q, args = "SELECT * FROM invoices", ()
        if statuses:
            q += f" WHERE status IN ({','.join('?' * len(statuses))})"
            args = statuses
        return [self._row(r) for r in self.db.execute(q + " ORDER BY received_at DESC, id DESC", args)]

    def save(
        self,
        result: ProcessingResult,
        document: tuple[str, str, bytes] | None = None,
        received_at: datetime | None = None,
    ) -> ProcessingResult:
        inv = result.invoice
        result.status = "auto_approved" if result.decision.status == "auto_approved" else "pending_review"
        result.received_at = received_at or datetime.now(timezone.utc)
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO invoices (vendor_key, number_key, invoice_number, invoice_date, total,"
                " status, result_json, received_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    vendor_key(inv.vendor_name),
                    invoice_number_key(inv.invoice_number),
                    inv.invoice_number,
                    inv.invoice_date.isoformat(),
                    str(inv.total),
                    result.status,
                    "{}",
                    _iso(result.received_at),
                    _iso(result.received_at),
                ),
            )
            result.id = cur.lastrowid
            self.db.execute(
                "UPDATE invoices SET result_json = ? WHERE id = ?", (result.model_dump_json(), result.id)
            )
            if document:
                self.db.execute(
                    "INSERT INTO documents (invoice_id, filename, media_type, content) VALUES (?,?,?,?)",
                    (result.id, *document),
                )
            at = result.received_at
            self._log(result.id, "system", "received", result.source, at)
            self._log(result.id, result.decision.decided_by, result.status, result.decision.summary, at)
            if result.decision.guardrail_override:
                self._log(result.id, "guardrail", "override", "Agent approval overridden: failed checks go to a human", at)
        return result

    def document(self, invoice_id: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM documents WHERE invoice_id = ?", (invoice_id,)).fetchone()

    # -- approval workflow ----------------------------------------------------

    def review(
        self, invoice_id: int, action: str, user: User, note: str = "", at: datetime | None = None
    ) -> ProcessingResult:
        """Apply a reviewer action.

        pending_review  --approve--> approved, or pending_manager when a clerk
                                     approves above their limit
        pending_manager --approve--> approved (managers only)
        either          --reject--> rejected
        either          --request_correction--> correction_requested (note required)
        """
        with self.lock:
            result = self.get(invoice_id)
            if result is None:
                raise KeyError(invoice_id)
            if result.status not in OPEN_STATUSES:
                raise WorkflowError(f"Invoice {invoice_id} is {result.status.replace('_', ' ')}, not open for review")
            if result.status == "pending_manager" and user.role != "manager":
                raise WorkflowError("This invoice is waiting for a manager's approval")

            if action == "approve":
                limit = self.get_settings().clerk_approval_limit
                if user.role == "clerk" and result.invoice.total > limit:
                    new, logged = "pending_manager", "approved_level_1"
                else:
                    new, logged = "approved", "approved"
            elif action == "reject":
                new, logged = "rejected", "rejected"
            elif action == "request_correction":
                if not note.strip():
                    raise WorkflowError("Say what the vendor needs to correct")
                new, logged = "correction_requested", "correction_requested"
            else:
                raise WorkflowError("Unknown action")

            result.status = new
            with self.db:
                self.db.execute(
                    "UPDATE invoices SET status = ?, result_json = ?, updated_at = ? WHERE id = ?",
                    (new, result.model_dump_json(), _iso(at), invoice_id),
                )
                self._log(invoice_id, f"{user.name} ({user.role})", logged, note, at)
            return result

    # -- audit ----------------------------------------------------------------

    def audit(self, invoice_id: int | None = None, limit: int = 500) -> list[dict]:
        q, args = "SELECT * FROM audit_log", ()
        if invoice_id is not None:
            q, args = q + " WHERE invoice_id = ?", (invoice_id,)
        order = " ORDER BY at, id" if invoice_id is not None else " ORDER BY at DESC, id DESC"
        return [dict(r) for r in self.db.execute(q + order + f" LIMIT {int(limit)}", args)]

    def _log(self, invoice_id: int | None, actor: str, action: str, detail: str = "", at: datetime | None = None) -> None:
        self.db.execute(
            "INSERT INTO audit_log (invoice_id, at, actor, action, detail) VALUES (?,?,?,?,?)",
            (invoice_id, _iso(at), actor, action, detail),
        )

    # -- users ----------------------------------------------------------------

    def upsert_user(self, username: str, name: str, role: str, password: str) -> None:
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO users (username, name, role, password_hash) VALUES (?,?,?,?)"
                " ON CONFLICT(username) DO UPDATE SET name=excluded.name, role=excluded.role,"
                " password_hash=excluded.password_hash",
                (username, name, role, hash_password(password)),
            )

    def authenticate(self, username: str, password: str) -> User | None:
        r = self.db.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),)).fetchone()
        if r and verify_password(password, r["password_hash"]):
            return User(username=r["username"], name=r["name"], role=r["role"])
        return None

    def user(self, username: str) -> User | None:
        r = self.db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return User(username=r["username"], name=r["name"], role=r["role"]) if r else None

    # -- settings -------------------------------------------------------------

    def get_settings(self) -> AppSettings:
        r = self.db.execute("SELECT json FROM settings WHERE id = 1").fetchone()
        return AppSettings.model_validate_json(r["json"]) if r else AppSettings()

    def update_settings(self, new: AppSettings, user: User) -> AppSettings:
        old = self.get_settings()
        changes = [
            f"{k}: {getattr(old, k)} -> {getattr(new, k)}"
            for k in AppSettings.model_fields
            if getattr(old, k) != getattr(new, k)
        ]
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO settings (id, json) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET json=excluded.json",
                (new.model_dump_json(),),
            )
            if changes:
                self._log(None, f"{user.name} ({user.role})", "settings_changed", "; ".join(changes))
        return new

    # -- LLM usage cap --------------------------------------------------------

    def llm_calls_today(self) -> int:
        r = self.db.execute("SELECT calls FROM llm_usage WHERE day = ?", (date.today().isoformat(),)).fetchone()
        return r["calls"] if r else 0

    def record_llm_call(self) -> None:
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO llm_usage (day, calls) VALUES (?, 1)"
                " ON CONFLICT(day) DO UPDATE SET calls = calls + 1",
                (date.today().isoformat(),),
            )

    # -- reporting ------------------------------------------------------------

    def metrics(self, days: int = 56) -> dict:
        results = self.list()
        by_status = Counter(r.status for r in results)
        total = len(results)
        open_ = [r for r in results if r.status in OPEN_STATUSES]
        exceptions = Counter(c.name for r in results for c in r.checks if not c.passed)

        today = date.today()
        start = today - timedelta(days=days - 1)
        volume = {start + timedelta(d): {"auto": 0, "review": 0} for d in range(days)}
        for r in results:
            d = r.received_at.date() if r.received_at else None
            if d in volume:
                volume[d]["auto" if r.decision.status == "auto_approved" else "review"] += 1

        return {
            "total": total,
            "by_status": dict(by_status),
            "touchless_rate": round(by_status["auto_approved"] / total, 3) if total else 0,
            "open_count": len(open_),
            "open_amount": str(sum((r.invoice.total for r in open_), Decimal(0))),
            "approved_amount": str(
                sum((r.invoice.total for r in results if r.status in ("approved", "auto_approved")), Decimal(0))
            ),
            "exceptions": [{"check": k, "count": v} for k, v in exceptions.most_common()],
            "daily": [{"date": d.isoformat(), **v} for d, v in volume.items()],
            "llm_calls_today": self.llm_calls_today(),
        }

    def export_approved_csv(self) -> str:
        """Payment-ready rows for ERP posting: one row per approved invoice."""
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["invoice_id", "vendor_id", "vendor_name", "invoice_number", "invoice_date", "due_date",
                    "po_number", "currency", "subtotal", "tax", "total", "status", "approved_at"])
        rows = self.db.execute(
            "SELECT id, updated_at FROM invoices WHERE status IN ('approved', 'auto_approved') ORDER BY id"
        ).fetchall()
        for row in rows:
            r = self.get(row["id"])
            i = r.invoice
            w.writerow([r.id, r.vendor_id or "", i.vendor_name, i.invoice_number, i.invoice_date,
                        i.due_date or "", i.po_number or "", i.currency, i.subtotal, i.tax, i.total,
                        r.status, row["updated_at"]])
        return buf.getvalue()

    def reset(self) -> None:
        with self.lock, self.db:
            for table in ("documents", "audit_log", "invoices", "llm_usage", "settings"):
                self.db.execute(f"DELETE FROM {table}")
            self.db.execute("DELETE FROM sqlite_sequence WHERE name IN ('invoices', 'audit_log')")

    @staticmethod
    def _row(r: sqlite3.Row) -> ProcessingResult:
        result = ProcessingResult.model_validate(json.loads(r["result_json"]))
        result.status = r["status"]
        return result
