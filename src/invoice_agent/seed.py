"""Demo data: users, settings and a month of processed invoices with reviewer activity.

All companies and people here are fictional. Invoices are processed by the
same pipeline as live uploads, in rules mode, so the demo costs nothing to
reset. Uploads made in the live demo go through the Claude agent.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .erp import ErpClient
from .models import User
from .pipeline import process_document
from .store import Store

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "pdf"
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "demo")

USERS = [
    ("alex.chen", "Alex Chen", "clerk"),
    ("priya.shah", "Priya Shah", "manager"),
]

# (sample file, username, action, note, days after receipt)
ACTIVITY = [
    ("05_acme_math_error.pdf", "alex.chen", "request_correction",
     "Emailed Acme billing: binder clips line should be 84.00, not 94.00. Waiting on a corrected invoice.", 1),
    ("08_keystone_near_duplicate.pdf", "alex.chen", "approve",
     "Confirmed with Keystone: second shipment for Line 2, separate release against PO-4504.", 1),
    ("09_acme_duplicate.pdf", "alex.chen", "reject",
     "Duplicate of INV-2026-0142 (already paid). Vendor resent with a different number format.", 0),
    ("10_northwind_po_overrun.pdf", "priya.shah", "approve",
     "Buyer confirmed change order CO-118 for the extra Buffalo loads; PO amendment in progress.", 2),
    ("12_redline_panel_upgrade.pdf", "alex.chen", "approve",
     "Matches the Bay 3 job spec and PO-4505. Over my limit, sending to Priya.", 1),
]

LAST_SAMPLE_DAY = date(2026, 12, 18)


def _shift() -> timedelta:
    """Keep the demo month ending near today, however long after 2026 it runs."""
    return max(date.today() - LAST_SAMPLE_DAY, timedelta(0))


def seed(store: Store, erp: ErpClient | None = None) -> int:
    erp = erp or ErpClient()
    store.reset()
    for username, name, role in USERS:
        store.upsert_user(username, name, role, DEMO_PASSWORD)

    fixtures = json.loads((SAMPLES / "fixtures.json").read_text())
    shift = _shift()
    ids: dict[str, int] = {}
    received: dict[str, datetime] = {}
    for i, (filename, meta) in enumerate(sorted(fixtures.items(), key=lambda kv: (kv[1]["received"], kv[0]))):
        day = date.fromisoformat(meta["received"]) + shift
        # 14:00-21:00 UTC is 9am-4pm US Eastern
        at = datetime.combine(day, time(14 + (i * 3) % 8, (i * 17) % 60), tzinfo=timezone.utc)
        result = process_document(
            (SAMPLES / filename).read_bytes(), filename, store, erp, use_llm=False, received_at=at
        )
        ids[filename], received[filename] = result.id, at

    users = {u: User(username=u, name=n, role=r) for u, n, r in USERS}
    for filename, username, action, note, days in ACTIVITY:
        at = received[filename] + timedelta(days=days, hours=2)
        store.review(ids[filename], action, users[username], note, at=at)
    return len(ids)


if __name__ == "__main__":
    print(f"Seeded {seed(Store())} invoices")
