# Runbook

Operations guide for the invoice processing service.

## Service at a glance

| | |
|---|---|
| Health check | `GET /healthz` returns `{"status":"ok"}` |
| API docs | `/api/docs` (OpenAPI) |
| Data | SQLite at `INVOICE_DB` (default `/app/var/invoices.db` in the container) |
| Logs | stdout (Render: *Logs* tab) |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | Enables Claude extraction and the review agent. Unset means rules mode. |
| `INVOICE_AGENT_MODE` | `auto` | `auto`, `llm` or `rules` |
| `INVOICE_AGENT_MODEL` | `claude-opus-5-5` | Model for extraction and review |
| `LLM_DAILY_LIMIT` | `200` | Max invoices reviewed by Claude per day; beyond it, rules mode |
| `UPLOADS_PER_HOUR` | `30` | Per-IP upload limit |
| `SESSION_SECRET` | random per start | Signs session cookies. Set it, or users are signed out on restart. |
| `HTTPS_ONLY` | unset | `1` to mark cookies Secure |
| `DEMO_MODE` | `1` | Seeds demo users and invoices when the database is empty; enables reset |
| `DEMO_PASSWORD` | `demo` | Password for the demo accounts |
| `ERP_BASE_URL` | unset | Real ERP base URL. Unset uses the bundled mock ERP. |

Business rules (limits, PO threshold, duplicate window, tolerance) are changed by a manager
under **Settings**, and every change is audited.

## Common tasks

**Reset demo data:** Settings → *Reset demo data* (manager), or `POST /api/demo/reset`.
On Render's free plan the disk is ephemeral, so the demo also resets on every deploy or restart.

**Re-seed locally:**

```bash
uv run invoice-agent --db data/invoices.db seed
```

**Process a file from the command line:**

```bash
uv run invoice-agent process samples/pdf/05_acme_math_error.pdf
uv run invoice-agent queue
uv run invoice-agent review 5 approve --reviewer "Alex Chen" --note "Vendor confirmed"
```

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Banner says "AI review is off" | No API key, or `INVOICE_AGENT_MODE=rules` | Set `ANTHROPIC_API_KEY` in the host's secret store and redeploy |
| Uploads of new PDFs return 422 | Rules mode can only read bundled samples and labeled text | Enable AI, or upload a bundled sample |
| Invoices routed by rules while AI is on | Daily limit reached, or API error/refusal | Check `ai_calls_left_today` in `/api/config` and the logs |
| Users signed out after a restart | `SESSION_SECRET` not set | Set a fixed secret |
| 429 on upload | Per-IP rate limit | Wait an hour or raise `UPLOADS_PER_HOUR` |
| Duplicate flagged on a legitimate re-bill | Same vendor and amount within the window | Reviewer approves with a note, or a manager shortens the window |

## Cost control

- Set a monthly spend limit on the Anthropic organization (Console → *Limits*).
- `LLM_DAILY_LIMIT` caps Claude-reviewed invoices per day; extraction plus review is roughly 2 to 4 API calls per invoice.
- Bundled samples never call the API in rules mode.
