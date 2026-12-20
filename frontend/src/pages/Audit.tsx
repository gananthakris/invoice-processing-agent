import { Link } from 'react-router'
import { api } from '../api'
import { ErrorNote, Loading, PageHeader } from '../components'
import { dateTime, label } from '../format'
import { useLoad } from '../useLoad'

export function Audit() {
  const [rows, err] = useLoad(api.audit)
  if (err) return <ErrorNote message={err} />
  if (!rows) return <Loading />
  return (
    <>
      <PageHeader title="Audit log" subtitle="Every system decision, guardrail override, human action and settings change. Append-only." />
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[760px]">
          <thead className="border-b border-slate-200 bg-slate-50"><tr><th className="th">When</th><th className="th">Invoice</th><th className="th">Actor</th><th className="th">Action</th><th className="th">Detail</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((a) => (
              <tr key={a.id}>
                <td className="td whitespace-nowrap text-slate-500">{dateTime(a.at)}</td>
                <td className="td">{a.invoice_id ? <Link className="text-brand-600 hover:underline" to={`/invoices/${a.invoice_id}`}>#{a.invoice_id}</Link> : '-'}</td>
                <td className="td whitespace-nowrap">{a.actor}</td>
                <td className="td whitespace-nowrap font-medium">{label(a.action)}</td>
                <td className="td max-w-md text-slate-600">{a.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
