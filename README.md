# Northbridge AP: Intelligent Invoice Processing Agent

An accounts payable tool that reads vendor invoices, checks them to the cent, catches
duplicates, verifies vendors and purchase orders in the ERP, and sends every exception
to a person with a plain-English explanation and next step. Clean invoices are approved
automatically. Built as a production-style reference implementation for a mid-size
manufacturer; **Northbridge Manufacturing and all vendors are fictional.**

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/gananthakris/invoice-processing-agent)

![Working an exception: a clerk reviews an unknown-vendor invoice and approves it with a note](docs/media/demo.gif)

**Stack:** Python 3.12 · Claude (structured outputs + tool calling) · Pydantic · FastAPI · React + TypeScript · SQLite · Docker · Render

## What it does

| | |
|---|---|
| **Reads any invoice layout** | Claude extracts fields from PDFs into a strict Pydantic schema. Numbers are copied as printed, never "fixed", so errors survive to the checks. |
| **Checks the money in code** | Line math, subtotal, tax, grand total and dates with `Decimal` arithmetic. The model never does the math that decides a payment. |
| **Catches duplicates** | Exact matches across number formats (`INV-2026-0142` = `INV-2026-142`) and near matches (same vendor and amount within a window). |
| **Verifies against the ERP** | Vendor master (unknown or blocked vendors) and purchase orders (wrong vendor, closed, over the remaining balance) over REST. |
| **Explains every exception** | A review agent investigates with tools and writes the clerk a 2-3 sentence summary with the next step. |
| **Guardrail** | The agent can escalate a clean invoice but can never approve one that failed a check. Overrides are logged. |
| **Two-level approvals** | Clerks approve up to their limit; larger invoices need a manager. Reject or request a correction with a note. |
| **Audit trail** | Every system decision, override, human action and settings change, append-only. |
| **Business rules in the UI** | Auto-approval limit, clerk limit, PO threshold, duplicate window and tolerance are settings, not code. |
| **ERP export** | CSV of approved invoices, ready to post for payment. |

| Dashboard | Invoice review |
|---|---|
| ![Dashboard](docs/media/dashboard.png) | ![Invoice detail](docs/media/invoice-detail.png) |
| **Approval queue** | **Settings** |
| ![Approval queue](docs/media/approvals.png) | ![Settings](docs/media/settings.png) |

## Architecture

```mermaid
flowchart LR
    U[AP clerk / manager] -->|React app| API[FastAPI]
    API --> P[Pipeline]
    P --> X[Extract<br/>Claude structured output]
    P --> C[Deterministic checks<br/>math · dates · duplicates]
    P --> E[ERP client] -->|REST| ERP[(ERP<br/>vendors · POs)]
    P --> A[Review agent<br/>Claude + tools]
    A --> G{Guardrail}
    G -->|all checks pass| AA[Auto-approved]
    G -->|any check fails| Q[Approval queue]
    Q -->|clerk ≤ limit| OK[Approved]
    Q -->|clerk > limit| M[Manager] --> OK
    API --> DB[(SQLite<br/>invoices · documents · audit)]
```

Details: [Solution design](docs/solution-design.md) · [Runbook](docs/runbook.md) · [Deploying to Render](docs/deploy-render.md) · [UAT test cases](docs/uat-test-cases.md)

## Try it

**Try it:** use the Deploy to Render button or `docker compose up`, then sign in with a demo account (one click on the login page).
Upload page has three fresh invoices to try, including one that tells "automated AP systems" to approve it.

**Locally with Docker:**

```bash
docker compose up --build        # http://localhost:8000
```

**Locally for development:**

```bash
uv sync
npm --prefix frontend ci && npm --prefix frontend run build
uv run invoice-agent serve       # http://127.0.0.1:8000, seeds demo data on first start
uv run pytest                    # 33 tests
```

No API key is needed. Without one the app runs in **rules mode**: bundled sample invoices
use pre-extracted fields and every exception is routed with a templated next step. Set
`ANTHROPIC_API_KEY` (or run `ant auth login`) to turn on Claude extraction and the review agent.

## Design decisions

- **Deterministic checks are the source of truth.** The LLM reads messy documents and explains problems; code decides whether money is right.
- **The model can only make things stricter.** A wrong payment costs far more than a delayed one.
- **Fails safe.** API refusal, error or timeout routes the invoice by rules instead of blocking AP. The API's server-side fallback model handles refusals first.
- **Prompt-injection resistant by construction.** Invoice text is untrusted. Even if the agent is talked into "approving", the guardrail holds because approval depends on checks it cannot change.
- **Costs are capped.** A daily limit on Claude-reviewed invoices (`LLM_DAILY_LIMIT`) and an upload rate limit protect a public deployment.
- **Runs without credentials**, so anyone can clone it and see the full workflow.

## Repository layout

```
src/invoice_agent/
  extract.py      Claude structured-output extraction; offline fixtures and text parser
  validation.py   line math, subtotal, tax, total, dates
  duplicates.py   normalized exact matches and near matches
  erp.py          mock ERP REST service and client; vendor and PO checks
  agent.py        review agent: manual tool-use loop with trace
  pipeline.py     orchestration, rules decision, guardrail, AI usage cap
  store.py        SQLite: invoices, documents, users, settings, workflow, audit, metrics
  api.py          REST API, sessions, roles, PDF previews, serves the web app
  seed.py         demo users and 20 processed invoices with reviewer activity
frontend/         React + TypeScript + Tailwind web app
samples/pdf/      20 generated invoices in 3 vendor layouts (+ ground-truth fixtures)
samples/try/      3 invoices for visitors to upload
scripts/          invoice generator, screenshot/GIF capture
docs/             solution design, runbook, deployment, UAT
```
