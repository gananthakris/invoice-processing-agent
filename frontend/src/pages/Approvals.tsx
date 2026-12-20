import { Link } from 'react-router'
import { api, type InvoiceResult } from '../api'
import { useAuth } from '../auth'
import { ErrorNote, IssueChips, Loading, PageHeader, StatusBadge } from '../components'
import { date, money } from '../format'
import { useLoad } from '../useLoad'

function Queue({ title, rows, empty }: { title: string; rows: InvoiceResult[]; empty: string }) {
  return (
    <section className="mb-8">
      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">{title} · {rows.length}</h2>
      {!rows.length && <div className="card p-6 text-sm text-slate-500">{empty}</div>}
      <div className="grid gap-3">
        {rows.map((r) => (
          <Link key={r.id} to={`/invoices/${r.id}`} className="card block p-5 transition-shadow hover:shadow-md">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="font-semibold text-slate-900">{r.invoice.vendor_name} <span className="font-normal text-slate-500">· {r.invoice.invoice_number}</span></div>
                <div className="mt-0.5 text-xs text-slate-500">#{r.id} · received {date(r.received_at)} · due {date(r.invoice.due_date)}</div>
              </div>
              <div className="text-right">
                <div className="text-lg font-semibold tabular-nums">{money(r.invoice.total, r.invoice.currency)}</div>
                <StatusBadge status={r.status} />
              </div>
            </div>
            <p className="mt-3 text-sm text-slate-600">{r.decision.summary}</p>
            <div className="mt-3"><IssueChips checks={r.checks} reasons={r.decision.reasons} /></div>
          </Link>
        ))}
      </div>
    </section>
  )
}

export function Approvals() {
  const { user } = useAuth()
  const [rows, err] = useLoad(() => api.invoices('open'))
  if (err) return <ErrorNote message={err} />
  if (!rows) return <Loading />
  const byDue = (a: InvoiceResult, b: InvoiceResult) => (a.invoice.due_date ?? '').localeCompare(b.invoice.due_date ?? '')
  const manager = rows.filter((r) => r.status === 'pending_manager').sort(byDue)
  const review = rows.filter((r) => r.status === 'pending_review').sort(byDue)

  return (
    <>
      <PageHeader title="Approval queue" subtitle="Exceptions the system could not clear on its own, soonest due first" />
      {user?.role === 'manager'
        ? <><Queue title="Awaiting your final approval" rows={manager} empty="Nothing waiting for a manager." />
            <Queue title="Needs review" rows={review} empty="No exceptions to review." /></>
        : <><Queue title="Needs review" rows={review} empty="No exceptions to review." />
            <Queue title="Sent to a manager" rows={manager} empty="Nothing waiting on a manager." /></>}
    </>
  )
}
