import { api } from '../api'
import { ErrorNote, Loading, PageHeader } from '../components'
import { label, money } from '../format'
import { useLoad } from '../useLoad'

export function Vendors() {
  const [vendors, e1] = useLoad(api.vendors)
  const [pos, e2] = useLoad(api.purchaseOrders)
  if (e1 || e2) return <ErrorNote message={(e1 || e2)!} />
  if (!vendors || !pos) return <Loading />
  const vendorName = Object.fromEntries(vendors.map((v) => [v.vendor_id, v.name]))

  return (
    <>
      <PageHeader title="Vendors & purchase orders" subtitle="Read from the ERP over its REST API. Edits happen in the ERP, not here." />
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[640px]">
          <thead className="border-b border-slate-200 bg-slate-50"><tr><th className="th">ID</th><th className="th">Vendor</th><th className="th">Category</th><th className="th">Terms</th><th className="th">Status</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {vendors.map((v) => (
              <tr key={v.vendor_id}>
                <td className="td text-slate-500">{v.vendor_id}</td>
                <td className="td font-medium">{v.name}</td>
                <td className="td text-slate-600">{v.category ?? '-'}</td>
                <td className="td text-slate-600">{v.payment_terms}</td>
                <td className="td">
                  <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${v.status === 'active' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`}>{label(v.status)}</span>
                  {v.block_reason && <div className="mt-1 text-xs text-slate-500">{v.block_reason}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 className="mt-10 mb-3 text-lg font-semibold text-slate-900">Purchase orders</h2>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[760px]">
          <thead className="border-b border-slate-200 bg-slate-50"><tr><th className="th">PO</th><th className="th">Vendor</th><th className="th">Description</th><th className="th">Status</th><th className="th text-right">Amount</th><th className="th w-56">Invoiced</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {pos.map((p) => {
              const used = Number(p.invoiced_to_date) / Number(p.amount)
              return (
                <tr key={p.po_number}>
                  <td className="td font-medium">{p.po_number}</td>
                  <td className="td text-slate-600">{vendorName[p.vendor_id] ?? p.vendor_id}</td>
                  <td className="td text-slate-600">{p.description ?? '-'}</td>
                  <td className="td text-slate-600">{label(p.status)}</td>
                  <td className="td text-right tabular-nums">{money(p.amount)}</td>
                  <td className="td">
                    <div className="h-2 rounded-full bg-slate-100"><div className={`h-2 rounded-full ${used >= 0.9 ? 'bg-amber-500' : 'bg-brand-500'}`} style={{ width: `${Math.min(used, 1) * 100}%` }} /></div>
                    <div className="mt-1 text-xs text-slate-500">{money(p.remaining)} left</div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}
