# Intelligent Invoice Processing Agent

An accounts payable agent that reads an invoice, checks the math, catches duplicates,
verifies the vendor and purchase order against an ERP, and sends anything suspicious
to a human approval queue. Clean invoices are approved automatically.

**Stack:** Python 3.12, Claude (tool calling + structured outputs), Pydantic, FastAPI, SQLite, Docker

```mermaid
flowchart LR
    A[Invoice<br/>PDF or text] --> B[Extract<br/>Claude structured output]
    B --> C[Pydantic Invoice]
    C --> D[Deterministic checks<br/>math, dates, duplicates, ERP]
    D --> E[Review agent<br/>Claude + tools]
    E --> F{Guardrail}
    F -->|all checks pass| G[Auto-approved]
    F -->|any check fails| H[Human approval queue]
    H --> I[Approve / Reject]
    G & I --> J[(Audit log)]
```

## Run it in one minute

No API key needed: without credentials it runs in **rules mode** (deterministic
extractor and routing). Add a key to switch on the Claude agent.

```bash
uv sync
uv run invoice-agent process samples/*.txt
```

```
[APPROVED] #1 01_clean.txt: Acme Office Supplies Inc. INV-2026-0142 USD 1425.60
[REVIEW  ] #2 02_math_error.txt: ... FAIL line_item_math: 20 x 4.20 = 84.00, invoice says 94.00
[REVIEW  ] #3 03_duplicate.txt: ... FAIL duplicate: Same vendor and invoice number as invoice #1
[REVIEW  ] #4 04_unknown_vendor.txt: ... FAIL vendor_master: not in the vendor master
[REVIEW  ] #5 05_po_over_budget.txt: ... FAIL purchase_order: 4335.00 exceeds the 3000.00 left on PO-4501
[REVIEW  ] #6 06_blocked_vendor.txt: ... FAIL vendor_master: blocked, W-9 expired; no PO above 1000.00
```

Web UI and API:

```bash
uv run invoice-agent serve          # http://127.0.0.1:8000
# or
docker compose up --build
```

With Claude:

```bash
export ANTHROPIC_API_KEY=...        # or: ant auth login
uv run invoice-agent process samples/*.txt -v   # -v prints every agent tool call
```

## What each stage does

| Stage | Where | Notes |
|---|---|---|
| Extraction | `extract.py` | Claude structured output into a Pydantic schema; reads PDFs directly. The prompt tells the model to copy numbers as printed, never fix them, so errors survive to the checks. A rules parser handles the sample format offline. |
| Financial validation | `validation.py` | Line math, subtotal, tax, grand total, dates. `Decimal` arithmetic with a one-cent tolerance. |
| Duplicate detection | `duplicates.py` | Normalized vendor and invoice number (`INV-2026-0142` = `inv 2026 142`) for exact matches; same vendor + amount within 7 days flags a near match. Rejected invoices don't count. |
| ERP lookup | `erp.py` | Mock ERP served over REST (`/erp/docs`). Vendor master (fuzzy name match, blocked vendors) and PO checks (owner, status, remaining balance). Set `ERP_BASE_URL` to point at a real service. |
| Review agent | `agent.py` | Manual tool-use loop. Claude calls `get_validation_results`, `check_duplicates`, `lookup_vendor`, `lookup_purchase_order`, then `submit_decision` with a summary written for the AP clerk. Every call is stored as a trace. |
| Guardrail | `pipeline.py` | The agent can escalate a clean invoice, but cannot approve one that failed a check. Overrides are written to the audit log. |
| Approval queue | `api.py`, `store.py` | `GET /approvals`, `POST /approvals/{id}` with approve/reject, reviewer and note. Every action lands in `GET /audit`. |

## Design decisions

- **Deterministic checks are the source of truth.** Money math is done in code, not by the model. The LLM's job is reading messy documents and explaining problems in plain language.
- **The model can only make things stricter.** A wrong payment costs far more than a delayed one, so failed checks always reach a human, whatever the agent says.
- **Fails safe.** If the API refuses, errors or never submits a decision, the invoice is routed by rules. Refusals also use the API's server-side fallback model first.
- **Runs without credentials.** Reviewers can clone and run it with zero setup; the same pipeline switches to Claude when a key is present.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/invoices` | Upload a `.txt` or `.pdf` invoice |
| POST | `/invoices/text` | Submit invoice text as JSON |
| GET | `/invoices`, `/invoices/{id}` | Processed invoices with checks, decision and agent trace |
| GET | `/approvals` | Invoices waiting for a human |
| POST | `/approvals/{id}` | `{"action": "approve" \| "reject", "reviewer": "...", "note": "..."}` |
| GET | `/audit` | Audit log, optionally `?invoice_id=` |
| GET | `/erp/...` | The mock ERP |

Interactive docs at `/docs`.

## Tests

```bash
uv run pytest
```

23 tests cover the checks, all six sample scenarios end to end, the API and approval
flow, and the agent loop against a scripted Claude client (parallel tool calls,
guardrail override, refusal fallback, tool errors).

## Configuration

| Variable | Default | |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | Enables Claude extraction and the review agent |
| `INVOICE_AGENT_MODE` | `auto` | `llm`, `rules` or `auto` (LLM when a key is set) |
| `INVOICE_AGENT_MODEL` | `claude-opus-5-5` | |
| `INVOICE_DB` | `data/invoices.db` | SQLite path |
| `ERP_BASE_URL` | unset | Use a real ERP instead of the in-process mock |
