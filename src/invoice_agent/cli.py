"""Command line: process files, show the approval queue, or start the API."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .erp import ErpClient
from .extract import ExtractionError
from .llm import llm_available
from .models import OPEN_STATUSES, ProcessingResult, User
from .pipeline import process_document
from .store import DEFAULT_DB, Store, WorkflowError

ICON = {"auto_approved": "APPROVED", "needs_review": "REVIEW  "}


def _print(r: ProcessingResult, verbose: bool) -> None:
    inv = r.invoice
    print(f"[{ICON[r.decision.status]}] #{r.id} {r.source}: {inv.vendor_name} {inv.invoice_number} "
          f"{inv.currency} {inv.total}")
    for c in r.checks:
        if not c.passed or verbose:
            mark = "ok  " if c.passed else ("WARN" if c.severity == "warning" else "FAIL")
            print(f"      {mark} {c.name}: {c.detail}")
    print(f"      -> {r.decision.summary}")
    if r.decision.guardrail_override:
        print("      ! guardrail: agent approval overridden, failed checks go to a human")
    if verbose:
        for step in r.agent_trace:
            print(f"      tool {step.tool}({step.input})")
    print()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="invoice-agent", description=__doc__)
    p.add_argument("--db", default=os.environ.get("INVOICE_DB", DEFAULT_DB), help="SQLite path (default: %(default)s)")
    sub = p.add_subparsers(dest="cmd", required=True)

    proc = sub.add_parser("process", help="Process invoice files (.txt or .pdf)")
    proc.add_argument("files", nargs="+", type=Path)
    proc.add_argument("--mode", choices=["auto", "llm", "rules"], default="auto")
    proc.add_argument("-v", "--verbose", action="store_true", help="Show every check and agent tool call")

    sub.add_parser("queue", help="List invoices waiting for human review")

    rev = sub.add_parser("review", help="Approve or reject a queued invoice")
    rev.add_argument("invoice_id", type=int)
    rev.add_argument("action", choices=["approve", "reject", "request_correction"])
    rev.add_argument("--reviewer", required=True, help="Your name, recorded in the audit log")
    rev.add_argument("--role", choices=["clerk", "manager"], default="manager")
    rev.add_argument("--note", default="")

    srv = sub.add_parser("serve", help="Start the API and web UI")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)

    sub.add_parser("seed", help="Reset the database to the demo data set")

    args = p.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        os.environ["INVOICE_DB"] = args.db
        uvicorn.run("invoice_agent.api:app_factory", factory=True, host=args.host, port=args.port)
        return 0

    store = Store(args.db)

    if args.cmd == "process":
        use_llm = {"auto": None, "llm": True, "rules": False}[args.mode]
        mode = "llm" if (use_llm if use_llm is not None else llm_available()) else "rules"
        print(f"Mode: {mode}\n")
        erp = ErpClient()
        for f in sorted(args.files):
            try:
                _print(process_document(f.read_bytes(), f.name, store, erp, use_llm), args.verbose)
            except ExtractionError as e:
                print(f"[ERROR   ] {f.name}: {e}\n", file=sys.stderr)
        return 0

    if args.cmd == "seed":
        from .seed import seed

        print(f"Seeded {seed(store)} demo invoices into {args.db}")
        return 0

    if args.cmd == "queue":
        pending = store.list(OPEN_STATUSES)
        for r in pending:
            print(f"#{r.id} [{r.status}] {r.invoice.vendor_name} {r.invoice.invoice_number} {r.invoice.total}: "
                  f"{r.decision.summary}")
        print(f"{len(pending)} invoice(s) waiting for review")
        return 0

    if args.cmd == "review":
        try:
            user = User(username=args.reviewer, name=args.reviewer, role=args.role)
            r = store.review(args.invoice_id, args.action, user, args.note)
        except (KeyError, WorkflowError) as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
        print(f"#{r.id} {r.status.replace('_', ' ')} by {args.reviewer}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
