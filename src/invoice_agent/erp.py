"""Mock ERP exposed over REST, plus the client the agent uses to query it.

The ERP is a separate FastAPI app so the agent talks to it the same way it
would talk to SAP, NetSuite or Oracle: over HTTP. Point ERP_BASE_URL at a real
service to swap it out; by default the client calls the mock in-process.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException

from .duplicates import vendor_key
from .models import Check, Invoice

SEED = Path(os.environ.get("ERP_SEED", Path(__file__).resolve().parents[2] / "data" / "erp_seed.json"))


def create_erp_app(seed_path: Path = SEED) -> FastAPI:
    data = json.loads(seed_path.read_text())
    vendors = data["vendors"]
    pos = {po["po_number"].upper(): po for po in data["purchase_orders"]}
    app = FastAPI(title="Mock ERP")

    @app.get("/vendors")
    def list_vendors() -> list[dict]:
        return vendors

    @app.get("/purchase-orders")
    def list_pos() -> list[dict]:
        return [get_po(n) for n in pos]

    @app.get("/vendors/search")
    def search_vendor(name: str) -> dict:
        key = vendor_key(name)
        scored = sorted(
            ((SequenceMatcher(None, key, vendor_key(v["name"])).ratio(), v) for v in vendors),
            key=lambda x: x[0],
            reverse=True,
        )
        match = next((v for score, v in scored if score >= 0.9), None)
        return {
            "match": match,
            "candidates": [{"score": round(s, 2), **v} for s, v in scored[:3] if s >= 0.5],
        }

    @app.get("/purchase-orders/{po_number}")
    def get_po(po_number: str) -> dict:
        po = pos.get(po_number.upper())
        if not po:
            raise HTTPException(404, f"PO {po_number} not found")
        remaining = Decimal(po["amount"]) - Decimal(po["invoiced_to_date"])
        return {**po, "remaining": str(remaining)}

    return app


class ErpClient:
    def __init__(self, http: httpx.Client | None = None):
        if http is None:
            base = os.environ.get("ERP_BASE_URL")
            if base:
                http = httpx.Client(base_url=base, timeout=10)
            else:
                from fastapi.testclient import TestClient  # in-process mock

                http = TestClient(create_erp_app())
        self.http = http

    def lookup_vendor(self, name: str) -> dict:
        r = self.http.get("/vendors/search", params={"name": name})
        r.raise_for_status()
        return r.json()

    def vendors(self) -> list[dict]:
        return self.http.get("/vendors").raise_for_status().json()

    def purchase_orders(self) -> list[dict]:
        return self.http.get("/purchase-orders").raise_for_status().json()

    def lookup_po(self, po_number: str) -> dict | None:
        r = self.http.get(f"/purchase-orders/{po_number}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


def erp_checks(
    inv: Invoice, erp: ErpClient, po_required_above: Decimal = Decimal("1000")
) -> tuple[list[Check], str | None]:
    """Vendor master and PO checks. Returns the checks and the matched vendor id."""
    checks: list[Check] = []
    result = erp.lookup_vendor(inv.vendor_name)
    vendor = result["match"]

    if not vendor:
        near = ", ".join(f"{c['name']} ({c['score']})" for c in result["candidates"]) or "none"
        checks.append(
            Check(
                name="vendor_master",
                passed=False,
                detail=f"'{inv.vendor_name}' is not in the vendor master. Closest: {near}.",
            )
        )
    elif vendor["status"] != "active":
        checks.append(
            Check(
                name="vendor_master",
                passed=False,
                detail=f"{vendor['name']} ({vendor['vendor_id']}) is {vendor['status']}: "
                f"{vendor.get('block_reason', 'no reason given')}.",
            )
        )
    else:
        checks.append(
            Check(
                name="vendor_master",
                passed=True,
                detail=f"Matched active vendor {vendor['name']} ({vendor['vendor_id']}).",
            )
        )

    if not inv.po_number:
        needs_po = inv.total > po_required_above
        checks.append(
            Check(
                name="purchase_order",
                passed=not needs_po,
                detail=(
                    f"No PO on an invoice of {inv.total}; a PO is required above {po_required_above}."
                    if needs_po
                    else f"No PO; not required at or below {po_required_above}."
                ),
            )
        )
        return checks, vendor["vendor_id"] if vendor else None

    po = erp.lookup_po(inv.po_number)
    problems = []
    if not po:
        problems.append(f"{inv.po_number} does not exist in the ERP")
    else:
        if vendor and po["vendor_id"] != vendor["vendor_id"]:
            problems.append(f"{inv.po_number} belongs to vendor {po['vendor_id']}, not {vendor['vendor_id']}")
        if po["status"] != "open":
            problems.append(f"{inv.po_number} is {po['status']}")
        remaining = Decimal(po["remaining"])
        if inv.total > remaining:
            problems.append(
                f"invoice total {inv.total} exceeds the {remaining} left on {inv.po_number} "
                f"(PO {po['amount']}, already invoiced {po['invoiced_to_date']})"
            )
    checks.append(
        Check(
            name="purchase_order",
            passed=not problems,
            detail="; ".join(problems)
            or f"{inv.po_number} is open for this vendor with {po['remaining']} remaining.",
        )
    )
    return checks, vendor["vendor_id"] if vendor else None
