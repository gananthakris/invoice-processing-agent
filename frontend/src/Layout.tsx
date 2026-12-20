import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { useAuth } from './auth'
import { useLoad } from './useLoad'
import { api } from './api'

const NAV = [
  { to: '/', label: 'Dashboard', icon: 'M3 12l9-8 9 8M5 10v10h14V10' },
  { to: '/approvals', label: 'Approvals', icon: 'M9 12l2 2 4-4M7 3h10l4 4v14H3V3z', badge: true },
  { to: '/invoices', label: 'Invoices', icon: 'M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6' },
  { to: '/upload', label: 'Upload', icon: 'M12 16V4m0 0l-4 4m4-4l4 4M4 16v4h16v-4' },
  { to: '/vendors', label: 'Vendors & POs', icon: 'M3 21h18M5 21V8l7-5 7 5v13M9 21v-6h6v6' },
  { to: '/audit', label: 'Audit log', icon: 'M12 8v4l3 2M21 12a9 9 0 11-18 0 9 9 0 0118 0z' },
  { to: '/settings', label: 'Settings', icon: 'M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z' },
]

export function Layout() {
  const { user, config, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [open] = useLoad(() => api.invoices('open'), [location.key])

  return (
    <div className="flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 hidden w-60 flex-col bg-brand-900 text-slate-300 md:flex">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          <div>
            <div className="text-sm font-semibold text-white">InvoiceGuard</div>
            <div className="text-xs text-slate-400">Northbridge Manufacturing AP</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === '/'}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${isActive ? 'bg-white/10 font-medium text-white' : 'hover:bg-white/5 hover:text-white'}`}>
              <svg viewBox="0 0 24 24" className="h-4.5 w-4.5 shrink-0" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round"><path d={n.icon} /></svg>
              <span className="flex-1">{n.label}</span>
              {n.badge && open && open.length > 0 && (
                <span className="rounded-full bg-amber-400 px-2 py-0.5 text-xs font-semibold text-amber-950">{open.length}</span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-white/10 px-5 py-4">
          <div className="text-sm font-medium text-white">{user?.name}</div>
          <div className="text-xs capitalize text-slate-400">AP {user?.role}</div>
          <button className="mt-3 text-xs text-slate-400 hover:text-white" onClick={async () => { await logout(); navigate('/login') }}>Sign out</button>
        </div>
      </aside>

      <div className="flex-1 md:pl-60">
        {config?.demo && (
          <div className="border-b border-amber-200 bg-amber-50 px-6 py-2 text-xs text-amber-900">
            Demo environment with fictional companies and data.{' '}
            {config.ai_enabled
              ? `New uploads are reviewed by the Claude agent (${config.ai_calls_left_today} AI reviews left today).`
              : 'AI review is off in this environment; uploads are routed by the rules engine.'}
          </div>
        )}
        <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 md:hidden">
          <span className="font-semibold">InvoiceGuard</span>
          <select className="input w-auto" value="" onChange={(e) => navigate(e.target.value)}>
            <option value="">Menu</option>
            {NAV.map((n) => <option key={n.to} value={n.to}>{n.label}</option>)}
          </select>
        </div>
        <main className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
