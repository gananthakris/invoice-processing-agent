import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, type Settings as S } from '../api'
import { useAuth } from '../auth'
import { ErrorNote, Loading, PageHeader } from '../components'
import { useLoad } from '../useLoad'

const FIELDS: { key: keyof S; title: string; help: string; prefix?: string; suffix?: string }[] = [
  { key: 'auto_approve_limit', title: 'Auto-approval limit', help: 'Invoices that pass every check at or below this amount are approved without anyone touching them.', prefix: '$' },
  { key: 'clerk_approval_limit', title: 'Clerk approval limit', help: 'Clerks can approve exceptions up to this amount. Above it, a manager gives final approval.', prefix: '$' },
  { key: 'po_required_above', title: 'PO required above', help: 'Invoices above this amount must reference a purchase order.', prefix: '$' },
  { key: 'duplicate_window_days', title: 'Possible-duplicate window', help: 'Same vendor and same amount within this many days is flagged as a possible duplicate.', suffix: 'days' },
  { key: 'amount_tolerance', title: 'Rounding tolerance', help: 'How far line math, tax and totals may be off before the check fails.', prefix: '$' },
]

export function Settings() {
  const { user, config } = useAuth()
  const navigate = useNavigate()
  const [saved, err, reload] = useLoad(api.settings)
  const [form, setForm] = useState<S | null>(null)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (saved) setForm(saved) }, [saved])
  const canEdit = user?.role === 'manager'

  if (err) return <ErrorNote message={err} />
  if (!form) return <Loading />

  const save = async () => {
    setBusy(true); setMsg('')
    try { await api.saveSettings(form); reload(); setMsg('Saved. New invoices use these rules; the change is in the audit log.') }
    catch (e) { setMsg((e as Error).message) }
    finally { setBusy(false) }
  }

  const reset = async () => {
    if (!confirm('Reset the demo? This restores the 20 sample invoices and removes uploads and changes.')) return
    setBusy(true)
    await api.resetDemo()
    navigate('/')
  }

  return (
    <>
      <PageHeader title="Settings" subtitle={canEdit ? 'Business rules for invoice routing.' : 'Business rules for invoice routing. Only managers can change them.'} />
      <div className="card max-w-3xl divide-y divide-slate-100">
        {FIELDS.map((f) => (
          <div key={f.key} className="grid gap-3 p-5 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label className="font-medium text-slate-800" htmlFor={f.key}>{f.title}</label>
              <p className="mt-0.5 text-sm text-slate-500">{f.help}</p>
            </div>
            <div className="flex items-center gap-2">
              {f.prefix && <span className="text-slate-500">{f.prefix}</span>}
              <input id={f.key} className="input" type="number" min={0} step={f.key === 'duplicate_window_days' ? 1 : 0.01}
                disabled={!canEdit} value={String(form[f.key])}
                onChange={(e) => setForm({ ...form, [f.key]: f.key === 'duplicate_window_days' ? Number(e.target.value) : e.target.value })} />
              {f.suffix && <span className="text-sm text-slate-500">{f.suffix}</span>}
            </div>
          </div>
        ))}
        {canEdit && (
          <div className="flex items-center gap-4 p-5">
            <button className="btn-primary" onClick={save} disabled={busy}>Save changes</button>
            {msg && <span className="text-sm text-slate-600">{msg}</span>}
          </div>
        )}
      </div>

      {config?.demo && canEdit && (
        <div className="card mt-8 max-w-3xl p-5">
          <h2 className="font-medium text-slate-800">Demo data</h2>
          <p className="mt-1 text-sm text-slate-500">Put everything back to the starting state. The demo also resets itself when the server restarts.</p>
          <button className="btn-danger mt-3" onClick={reset} disabled={busy}>Reset demo data</button>
        </div>
      )}
    </>
  )
}
