import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router'
import { useAuth } from '../auth'

export function Login() {
  const { user, config, login } = useAuth()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  const submit = async (e?: FormEvent, u = username, p = password) => {
    e?.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(u, p)
      navigate('/')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen">
      <div className="hidden flex-1 flex-col justify-between bg-brand-900 p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="h-9 w-9" />
          <span className="text-lg font-semibold">Northbridge AP</span>
        </div>
        <div className="max-w-md">
          <h1 className="text-3xl font-semibold leading-tight">Every invoice checked before a dollar leaves the building.</h1>
          <ul className="mt-8 space-y-3 text-sm text-slate-300">
            {[
              'Reads PDF invoices in any vendor layout',
              'Checks line math, tax and totals to the cent',
              'Catches duplicates, unknown vendors and PO overruns',
              'An AI agent explains each exception; people approve',
              'Two-level approvals and a complete audit trail',
            ].map((t) => (
              <li key={t} className="flex gap-3"><span className="text-teal-300">✓</span>{t}</li>
            ))}
          </ul>
        </div>
        <div className="text-xs text-slate-400">Northbridge Manufacturing is a fictional company. Demo data only.</div>
      </div>

      <div className="flex flex-1 items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-semibold text-slate-900">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500">Accounts payable workspace</p>
          <form onSubmit={submit} className="mt-8 space-y-4">
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700" htmlFor="u">Username</label>
              <input id="u" className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700" htmlFor="p">Password</label>
              <input id="p" type="password" className="input" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            {error && <p className="text-sm text-red-600">{error}</p>}
            <button className="btn-primary w-full" disabled={busy || !username || !password}>{busy ? 'Signing in...' : 'Sign in'}</button>
          </form>

          {config?.demo && config.demo_password && (
            <div className="mt-8 rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-sm font-medium text-slate-800">Demo accounts</div>
              <p className="mt-1 text-xs text-slate-500">Password for both: <code className="rounded bg-slate-100 px-1">{config.demo_password}</code></p>
              <div className="mt-3 grid gap-2">
                {config.demo_users.map((u) => (
                  <button key={u.username} className="btn-secondary justify-between" disabled={busy}
                    onClick={() => submit(undefined, u.username, config.demo_password!)}>
                    <span>{u.name}</span>
                    <span className="text-xs capitalize text-slate-500">AP {u.role} →</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
