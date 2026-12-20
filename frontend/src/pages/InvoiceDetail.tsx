import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, type InvoiceResult, type User } from '../api'
import { useAuth } from '../auth'
import { CheckRow, ErrorNote, Loading, StatusBadge } from '../components'
import { date, dateTime, label, money } from '../format'
import { useLoad } from '../useLoad'

function ReviewPanel({ r, user, onDone }: { r: InvoiceResult; user: User; onDone: (r: InvoiceResult) => void }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const open = r.status === 'pending_review' || r.status === 'pending_manager'
  const managerOnly = r.status === 'pending_manager' && user.role !== 'manager'

  if (!open) return null
  if (managerOnly) {
    return <div className="card p-5 text-sm text-slate-600">Approved at level 1. Waiting for a manager to give final approval.</div>
  }

  const act = async (action: string) => {
    setBusy(action)
    setError('')
    try {
      onDone(await api.review(r.id, action, note))
      setNote('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
    }
  }

  const needsSecondLevel = user.role === 'clerk' && r.status === 'pending_review'
  return (
    <div className="card p-5">
      <h3 className="font-semibold text-slate-900">Your decision</h3>
      {needsSecondLevel && (
        <p className="mt-1 text-xs text-slate-500">Clerks approve up to the clerk limit in Settings; larger invoices then go to a manager.</p>
      )}
      <textarea className="input mt-3 h-20" placeholder="Note for the audit log (required to request a correction)"
        value={note} onChange={(e) => setNote(e.target.value)} />
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn-primary" disabled={!!busy} onClick={() => act('approve')}>{busy === 'approve' ? 'Saving...' : 'Approve'}</button>
        <button className="btn-secondary" disabled={!!busy} onClick={() => act('request_correction')}>Request correction</button>
        <button className="btn-danger" disabled={!!busy} onClick={() => act('reject')}>Reject</button>
      </div>
    </div>
  )
}

export function InvoiceDetail() {
  const id = Number(useParams().id)
  const { user } = useAuth()
  const [r, err, reload] = useLoad(() => api.invoice(id), [id])
  const [audit, , reloadAudit] = useLoad(() => api.invoiceAudit(id), [id])
  const [showTrace, setShowTrace] = useState(false)
  if (err) return <ErrorNote message={err} />
  if (!r || !user) return <Loading />
  const inv = r.invoice
  const failed = r.checks.filter((c) => !c.passed)

  return (
    <>
      <Link to="/invoices" className="text-sm text-slate-500 hover:text-slate-800">← Invoices</Link>
      <div className="mt-2 mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{inv.vendor_name} · {inv.invoice_number}</h1>
          <p className="mt-1 text-sm text-slate-500">
            #{r.id} · received {dateTime(r.received_at)} · {money(inv.total, inv.currency)}
          </p>
        </div>
        <StatusBadge status={r.status} />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <div className="card self-start overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5 text-sm">
            <span className="truncate text-slate-600">{r.source}</span>
            <a className="font-medium text-brand-600 hover:underline" href={`/api/invoices/${r.id}/document`} target="_blank" rel="noreferrer">Open original</a>
          </div>
          {r.source.toLowerCase().endsWith('.pdf')
            ? <img src={`/api/invoices/${r.id}/preview.png`} alt={`Invoice ${inv.invoice_number} from ${inv.vendor_name}`} className="w-full" />
            : <div className="p-6 text-sm text-slate-500">Text invoice. Use "Open original" to view it.</div>}
        </div>

        <div className="space-y-6">
          <div className={`card border-l-4 p-5 ${failed.length || r.decision.status === 'needs_review' ? 'border-l-amber-500' : 'border-l-emerald-500'}`}>
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">{r.decision.decided_by === 'agent' ? 'AI review' : 'Automated review'}</h3>
              <span className="text-xs text-slate-500">
                {r.decision.decided_by === 'agent' ? 'Claude agent' : 'Rules engine'} · extracted by {r.extracted_by === 'llm' ? 'Claude' : 'offline parser'}
              </span>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-slate-700">{r.decision.summary}</p>
            {r.decision.guardrail_override && (
              <p className="mt-3 rounded-lg bg-violet-50 px-3 py-2 text-sm text-violet-800">
                Guardrail: the agent recommended approval, but this invoice failed a check, so it was sent to a person.
              </p>
            )}
            {r.agent_trace.length > 0 && (
              <button className="mt-3 text-xs font-medium text-brand-600 hover:underline" onClick={() => setShowTrace(!showTrace)}>
                {showTrace ? 'Hide' : 'Show'} agent tool calls ({r.agent_trace.length})
              </button>
            )}
            {showTrace && (
              <ol className="mt-2 space-y-1 rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-600">
                {r.agent_trace.map((t, i) => <li key={i}>{i + 1}. {t.tool}({JSON.stringify(t.input)})</li>)}
              </ol>
            )}
          </div>

          <ReviewPanel r={r} user={user} onDone={() => { reload(); reloadAudit() }} />

          <div className="card p-5">
            <h3 className="font-semibold text-slate-900">Checks</h3>
            <ul className="mt-2 divide-y divide-slate-100">
              {[...r.checks].sort((a, b) => Number(a.passed) - Number(b.passed)).map((c) => <CheckRow key={c.name} check={c} />)}
            </ul>
          </div>

          <div className="card p-5">
            <h3 className="font-semibold text-slate-900">Extracted data</h3>
            <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
              {[
                ['Vendor ID', r.vendor_id ?? 'Not matched'], ['Invoice date', date(inv.invoice_date)], ['Due date', date(inv.due_date)],
                ['PO', inv.po_number ?? 'None'], ['Currency', inv.currency], ['Source file', r.source],
              ].map(([k, v]) => (
                <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="truncate font-medium text-slate-800" title={v}>{v}</dd></div>
              ))}
            </dl>
            <table className="mt-4 w-full text-sm">
              <thead className="border-b border-slate-200"><tr><th className="py-2 text-left font-medium text-slate-500">Item</th><th className="py-2 text-right font-medium text-slate-500">Qty</th><th className="py-2 text-right font-medium text-slate-500">Price</th><th className="py-2 text-right font-medium text-slate-500">Amount</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {inv.line_items.map((li, i) => (
                  <tr key={i}><td className="py-2 pr-2">{li.description}</td><td className="py-2 text-right tabular-nums">{li.quantity}</td><td className="py-2 text-right tabular-nums">{money(li.unit_price)}</td><td className="py-2 text-right tabular-nums">{money(li.amount)}</td></tr>
                ))}
              </tbody>
              <tfoot className="text-slate-700">
                <tr><td colSpan={3} className="pt-3 text-right">Subtotal</td><td className="pt-3 text-right tabular-nums">{money(inv.subtotal)}</td></tr>
                <tr><td colSpan={3} className="text-right">Tax{inv.tax_rate ? ` (${(Number(inv.tax_rate) * 100).toFixed(3).replace(/\.?0+$/, '')}%)` : ''}</td><td className="text-right tabular-nums">{money(inv.tax)}</td></tr>
                <tr className="font-semibold"><td colSpan={3} className="text-right">Total</td><td className="text-right tabular-nums">{money(inv.total)}</td></tr>
              </tfoot>
            </table>
          </div>

          <div className="card p-5">
            <h3 className="font-semibold text-slate-900">History</h3>
            <ol className="mt-3 space-y-3 border-l border-slate-200 pl-4">
              {(audit ?? []).map((a) => (
                <li key={a.id} className="relative">
                  <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full bg-slate-300" />
                  <div className="text-sm"><span className="font-medium">{label(a.action)}</span> <span className="text-slate-500">by {a.actor}</span></div>
                  <div className="text-xs text-slate-400">{dateTime(a.at)}</div>
                  {a.detail && a.action !== 'received' && <div className="mt-0.5 text-sm text-slate-600">{a.detail}</div>}
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </>
  )
}
