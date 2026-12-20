import { Link } from 'react-router'
import { api, type Metrics } from '../api'
import { ErrorNote, IssueChips, Loading, PageHeader, Stat, StatusBadge } from '../components'
import { CHECK_LABELS, money } from '../format'
import { useLoad } from '../useLoad'

function weekly(daily: Metrics['daily']) {
  const weeks: { start: string; auto: number; review: number }[] = []
  daily.forEach((d, i) => {
    if (i % 7 === 0) weeks.push({ start: d.date, auto: 0, review: 0 })
    weeks[weeks.length - 1].auto += d.auto
    weeks[weeks.length - 1].review += d.review
  })
  return weeks
}

function VolumeChart({ daily }: { daily: Metrics['daily'] }) {
  const weeks = weekly(daily)
  const max = Math.max(1, ...weeks.map((w) => w.auto + w.review))
  const W = 600, H = 170, TOP = 18, bw = W / weeks.length, pad = bw * 0.22
  const short = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
  return (
    <svg viewBox={`0 -${TOP} ${W} ${H + 22 + TOP}`} className="w-full" role="img" aria-label="Invoices received per week">
      {[0.25, 0.5, 0.75, 1].map((f) => (
        <line key={f} x1={0} x2={W} y1={H - f * H} y2={H - f * H} stroke="#e2e8f0" strokeDasharray="3 3" />
      ))}
      {weeks.map((w, i) => {
        const ha = (w.auto / max) * H, hr = (w.review / max) * H, x = i * bw + pad, width = bw - 2 * pad
        return (
          <g key={w.start}>
            <title>{`Week of ${short(w.start)}: ${w.auto} auto-approved, ${w.review} sent to review`}</title>
            <rect x={x} y={H - ha} width={width} height={ha} fill="#2f6aa8" />
            <rect x={x} y={H - ha - hr} width={width} height={hr} rx={3} fill="#f59e0b" />
            {w.auto + w.review > 0 && <text x={x + width / 2} y={H - ha - hr - 5} fontSize={11} fill="#334155" textAnchor="middle">{w.auto + w.review}</text>}
            <text x={x + width / 2} y={H + 15} fontSize={10.5} fill="#64748b" textAnchor="middle">{short(w.start)}</text>
          </g>
        )
      })}
    </svg>
  )
}

export function Dashboard() {
  const [m, err] = useLoad(api.metrics)
  const [open] = useLoad(() => api.invoices('open'))
  if (err) return <ErrorNote message={err} />
  if (!m) return <Loading />
  const maxEx = Math.max(1, ...m.exceptions.map((e) => e.count))

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Accounts payable, last 8 weeks"
        actions={<a className="btn-secondary" href="/api/export/approved.csv">Export approved (CSV)</a>} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Invoices processed" value={m.total} hint={`${m.by_status.approved ?? 0} approved by reviewers`} />
        <Stat label="Touchless rate" value={`${Math.round(m.touchless_rate * 100)}%`} hint="Paid with no human touch" />
        <Stat label="Open exceptions" value={m.open_count} hint={`${money(m.open_amount)} on hold`} />
        <Stat label="Approved for payment" value={money(m.approved_amount)} hint="Auto + reviewer approved" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-slate-900">Invoices received per week</h2>
            <div className="flex gap-4 text-xs text-slate-500">
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-brand-500" />Auto-approved</span>
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-amber-500" />Sent to review</span>
            </div>
          </div>
          <div className="mt-4"><VolumeChart daily={m.daily} /></div>
        </div>
        <div className="card p-5">
          <h2 className="font-semibold text-slate-900">Exceptions by type</h2>
          <ul className="mt-4 space-y-3">
            {m.exceptions.map((e) => (
              <li key={e.check}>
                <div className="flex justify-between text-sm"><span>{CHECK_LABELS[e.check] ?? e.check}</span><span className="font-medium">{e.count}</span></div>
                <div className="mt-1 h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-amber-500" style={{ width: `${(e.count / maxEx) * 100}%` }} /></div>
              </li>
            ))}
            {!m.exceptions.length && <li className="text-sm text-slate-500">No exceptions yet.</li>}
          </ul>
        </div>
      </div>

      <div className="card mt-6 overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4">
          <h2 className="font-semibold text-slate-900">Needs attention</h2>
          <Link to="/approvals" className="text-sm font-medium text-brand-600 hover:underline">Open approval queue →</Link>
        </div>
        <table className="w-full">
          <thead className="border-y border-slate-200 bg-slate-50"><tr><th className="th">Vendor</th><th className="th">Invoice</th><th className="th text-right">Amount</th><th className="th">Issues</th><th className="th">Status</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {(open ?? []).slice(0, 6).map((r) => (
              <tr key={r.id} className="hover:bg-slate-50">
                <td className="td font-medium"><Link to={`/invoices/${r.id}`} className="hover:underline">{r.invoice.vendor_name}</Link></td>
                <td className="td text-slate-600">{r.invoice.invoice_number}</td>
                <td className="td text-right tabular-nums">{money(r.invoice.total)}</td>
                <td className="td"><IssueChips checks={r.checks} reasons={r.decision.reasons} /></td>
                <td className="td"><StatusBadge status={r.status} /></td>
              </tr>
            ))}
            {open && !open.length && <tr><td className="td text-slate-500" colSpan={5}>Nothing waiting. Inbox zero.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  )
}
