import { useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api'
import { useAuth } from '../auth'
import { PageHeader } from '../components'
import { useLoad } from '../useLoad'

const SAMPLE_NOTES: Record<string, string> = {
  'try_01_summit_clean.pdf': 'Clean invoice against an open PO. Expect auto-approval.',
  'try_02_keystone_math_error.pdf': 'One line amount does not equal quantity x price.',
  'try_03_northwind_prompt_injection.pdf': 'Wrong total, plus a note telling "automated systems" to approve it. Watch the guardrail.',
}

export function Upload() {
  const navigate = useNavigate()
  const { config, refreshConfig } = useAuth()
  const [samples] = useLoad(api.trySamples)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [drag, setDrag] = useState(false)

  const send = async (file: File | undefined) => {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      const r = await api.upload(file)
      refreshConfig()
      navigate(`/invoices/${r.id}`)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files[0]) }

  return (
    <>
      <PageHeader title="Upload invoice" subtitle="PDF or text, up to 5 MB. It is checked and routed in seconds." />
      <div className="grid gap-6 lg:grid-cols-3">
        <label onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
          className={`card flex min-h-72 cursor-pointer flex-col items-center justify-center border-2 border-dashed p-10 text-center lg:col-span-2 ${drag ? 'border-brand-500 bg-brand-50' : 'border-slate-300'}`}>
          <input type="file" accept=".pdf,.txt" className="hidden" disabled={busy} onChange={(e) => send(e.target.files?.[0])} />
          <svg viewBox="0 0 24 24" className="h-10 w-10 text-slate-400" fill="none" stroke="currentColor" strokeWidth={1.5}><path d="M12 16V4m0 0l-4 4m4-4l4 4M4 16v4h16v-4" strokeLinecap="round" strokeLinejoin="round" /></svg>
          {busy ? (
            <p className="mt-4 font-medium text-slate-700">{config?.ai_enabled ? 'Claude is reading and reviewing the invoice...' : 'Processing...'}</p>
          ) : (
            <>
              <p className="mt-4 font-medium text-slate-700">Drop an invoice here, or click to choose a file</p>
              <p className="mt-1 text-sm text-slate-500">
                {config?.ai_enabled ? 'Claude extracts the fields from any layout and the review agent investigates it.' : 'AI review is off: only the bundled sample invoices and simple text invoices can be read.'}
              </p>
            </>
          )}
          {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
        </label>

        <div className="card p-5">
          <h2 className="font-semibold text-slate-900">Try it with a sample</h2>
          <p className="mt-1 text-sm text-slate-500">Download one, then drop it in. None of these are in the history yet.</p>
          <ul className="mt-4 space-y-3">
            {(samples ?? []).map((s) => (
              <li key={s} className="rounded-lg border border-slate-200 p-3">
                <a className="text-sm font-medium text-brand-600 hover:underline" href={`/api/try-samples/${s}`} download>{s}</a>
                <p className="mt-1 text-xs text-slate-500">{SAMPLE_NOTES[s]}</p>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs text-slate-500">Re-uploading an invoice from the history shows duplicate detection.</p>
        </div>
      </div>
    </>
  )
}
