import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { ErrorNote, IssueChips, Loading, PageHeader, StatusBadge } from '../components'
import { date, money } from '../format'
import { useLoad } from '../useLoad'

const TABS = [
  ['', 'All'], ['open', 'Open'], ['approved', 'Approved'],
  ['correction_requested', 'Correction requested'], ['rejected', 'Rejected'],
] as const

export function Invoices() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const [q, setQ] = useState('')
  const [rows, err] = useLoad(() => api.invoices(status || undefined), [status])

  const filtered = useMemo(() => {
    const t = q.trim().toLowerCase()
    return (rows ?? []).filter((r) => !t || `${r.invoice.vendor_name} ${r.invoice.invoice_number} ${r.invoice.po_number ?? ''}`.toLowerCase().includes(t))
  }, [rows, q])

  return (
    <>
      <PageHeader title="Invoices" subtitle="Every invoice received, newest first"
        actions={<Link to="/upload" className="btn-primary">Upload invoice</Link>} />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 rounded-lg bg-slate-200/60 p-1">
          {TABS.map(([v, l]) => (
            <button key={v} onClick={() => setParams(v ? { status: v } : {})}
              className={`rounded-md px-3 py-1.5 text-sm ${status === v ? 'bg-white font-medium text-slate-900 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>{l}</button>
          ))}
        </div>
        <input className="input max-w-xs" placeholder="Search vendor, invoice or PO" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {err && <ErrorNote message={err} />}
      {!rows ? <Loading /> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[760px]">
            <thead className="border-b border-slate-200 bg-slate-50">
              <tr><th className="th">#</th><th className="th">Vendor</th><th className="th">Invoice</th><th className="th">PO</th><th className="th">Received</th><th className="th text-right">Amount</th><th className="th">Issues</th><th className="th">Status</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50">
                  <td className="td text-slate-400">{r.id}</td>
                  <td className="td font-medium"><Link to={`/invoices/${r.id}`} className="hover:underline">{r.invoice.vendor_name}</Link></td>
                  <td className="td text-slate-600">{r.invoice.invoice_number}</td>
                  <td className="td text-slate-600">{r.invoice.po_number ?? '-'}</td>
                  <td className="td text-slate-600">{date(r.received_at)}</td>
                  <td className="td text-right tabular-nums">{money(r.invoice.total, r.invoice.currency)}</td>
                  <td className="td"><IssueChips checks={r.checks} reasons={r.decision.reasons} /></td>
                  <td className="td"><StatusBadge status={r.status} /></td>
                </tr>
              ))}
              {!filtered.length && <tr><td colSpan={8} className="td py-10 text-center text-slate-500">No invoices match.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
