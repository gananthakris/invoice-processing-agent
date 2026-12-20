# Solution Design: Intelligent Invoice Processing

**Client:** Northbridge Manufacturing (fictional) · **Function:** Accounts payable · **Status:** Reference implementation

## 1. Problem

Northbridge's AP team keys in 400 to 600 vendor invoices a month from email PDFs. Each one is
matched by hand against the vendor master and open purchase orders in the ERP. Typical failures:

- Arithmetic errors on vendor invoices (line totals, tax, grand total) that get paid as billed
- The same invoice paid twice when a vendor re-sends it with a reformatted number
- Payments to vendors whose onboarding is incomplete or whose account is on hold
- Invoices that exceed, or don't match, the purchase order they cite

## 2. Goals

| Goal | Measure |
|---|---|
| Touchless processing for clean invoices | Share of invoices approved with no human action (dashboard: *Touchless rate*) |
| Zero payments on invoices that fail a check | Guardrail: a failed check can never be auto-approved |
| Faster exception handling | Every exception arrives with the reason and a next step |
| Full auditability | Every decision and human action is in the audit log with who, when and why |

Out of scope: payment execution, vendor onboarding, GL coding.

## 3. Process flow

```mermaid
flowchart TD
    A([Invoice received: upload or email drop]) --> B[Extract fields<br/>Claude structured output]
    B --> C[Deterministic checks<br/>line math · subtotal · tax · total · dates]
    C --> D[Duplicate check<br/>exact and near matches]
    D --> E[ERP checks<br/>vendor master · purchase order]
    E --> F[Review agent<br/>investigates with tools, writes summary]
    F --> G{All checks passed<br/>and amount ≤ auto-approval limit?}
    G -- Yes, agent agrees --> H([Auto-approved])
    G -- No, or agent escalates --> I[Approval queue]
    I --> J{Reviewer action}
    J -- Reject --> K([Rejected])
    J -- Request correction --> L([Correction requested from vendor])
    J -- Approve --> M{Clerk and amount<br/>> clerk limit?}
    M -- Yes --> N[Manager final approval] --> O([Approved])
    M -- No --> O
    H --> P([Export to ERP for payment])
    O --> P

    classDef startEnd fill:#fde2e2,stroke:#c0392b,color:#000
    classDef process fill:#dbeafe,stroke:#2563eb,color:#000
    classDef decision fill:#dcfce7,stroke:#16a34a,color:#000
    classDef dead fill:#e5e7eb,stroke:#6b7280,color:#000
    class A,H,O,P startEnd
    class B,C,D,E,F,I,N process
    class G,J,M decision
    class K,L dead
```

## 4. Components

| Component | Responsibility | Notes |
|---|---|---|
| Extraction (`extract.py`) | PDF to a typed `ExtractedInvoice` | Claude reads the PDF natively (no OCR step). Prompt requires numbers copied as printed so errors are preserved. |
| Validation (`validation.py`) | Arithmetic and date checks | `Decimal`, configurable tolerance. The only place money is judged. |
| Duplicates (`duplicates.py`) | Exact and near duplicate detection | Vendor and invoice-number normalization; rejected invoices are ignored. |
| ERP client (`erp.py`) | Vendor and PO lookups over REST | Mock ERP in this repo; swap `ERP_BASE_URL` for the real one. |
| Review agent (`agent.py`) | Investigate, decide, explain | Claude with 5 strict tools. Manual loop so every step is traced and capped. |
| Guardrail (`pipeline.py`) | Enforce "never approve a failed invoice" | Applied after the agent, logged as an override. |
| Workflow store (`store.py`) | State, roles, audit, settings | SQLite for the reference build. Postgres for production. |
| API + web app | Review UI for clerks and managers | FastAPI + React. Session auth with roles. |

## 5. AI design

**Where the model is used:** reading documents of any layout, and writing the human explanation
of what is wrong and what to do. **Where it is not:** arithmetic, duplicate detection, ERP
matching, and the final approve/hold gate. These are deterministic and unit-tested.

**Model:** `claude-opus-5-5` with server-side fallback on refusals. Extraction runs at low effort;
the review agent at medium.

**Failure handling:**

| Situation | Behavior |
|---|---|
| API error, timeout, refusal, token limit | Routed by rules with a templated next step. AP is never blocked. |
| Agent tries to approve a failed invoice | Guardrail holds it for review and logs `guardrail_override`. |
| Prompt injection in invoice text | Treated as data. Even a compliant model cannot approve, because approval depends on checks the model cannot change. Covered by test and a demo sample. |
| Daily AI budget reached | Falls back to rules mode until the next day (`LLM_DAILY_LIMIT`). |

## 6. Security and controls

- Role-based access: clerks approve up to the clerk limit; managers give final approval above it and own settings.
- Segregation of duties: a clerk's approval of a large invoice only moves it to the manager queue.
- Append-only audit log of system decisions, overrides, reviewer actions and settings changes.
- Uploads limited to PDF and text, 5 MB, rate-limited per IP.
- Session cookies are signed, HTTPS-only in deployment.
- No invoice data is used for model training; API key held in the host's secret store.

## 7. Production path

| Reference build | Production |
|---|---|
| SQLite on the app disk | Managed Postgres with backups |
| Mock ERP REST service | ERP connector (NetSuite, SAP Business One, Dynamics) behind the same `ErpClient` interface |
| Upload page | Mailbox ingestion (AP inbox webhook) plus upload |
| Demo accounts | SSO (Okta / Entra ID) mapped to clerk and manager roles |
| CSV export | Direct posting of approved bills to the ERP |
