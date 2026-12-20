import type { ReactNode } from 'react'
import type { Check, Status } from './api'
import { CHECK_LABELS } from './format'

const STATUS_STYLE: Record<Status, [string, string]> = {
  auto_approved: ['Auto-approved', 'bg-emerald-50 text-emerald-700 ring-emerald-600/20'],
  approved: ['Approved', 'bg-emerald-50 text-emerald-700 ring-emerald-600/20'],
  pending_review: ['Needs review', 'bg-amber-50 text-amber-800 ring-amber-600/25'],
  pending_manager: ['Awaiting manager', 'bg-violet-50 text-violet-700 ring-violet-600/20'],
  rejected: ['Rejected', 'bg-red-50 text-red-700 ring-red-600/20'],
  correction_requested: ['Correction requested', 'bg-sky-50 text-sky-700 ring-sky-600/20'],
}

export function StatusBadge({ status }: { status: Status }) {
  const [text, cls] = STATUS_STYLE[status]
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${cls}`}>{text}</span>
}

export function IssueChips({ checks, reasons = [] }: { checks: Check[]; reasons?: string[] }) {
  const failed = checks.filter((c) => !c.passed)
  if (!failed.length && reasons.some((r) => r.startsWith('amount:')))
    return <span className="rounded bg-violet-100 px-1.5 py-0.5 text-xs font-medium text-violet-700">Over auto-approval limit</span>
  if (!failed.length) return <span className="text-xs text-slate-400">None</span>
  return (
    <div className="flex flex-wrap gap-1">
      {failed.map((c) => (
        <span key={c.name} className={`rounded px-1.5 py-0.5 text-xs font-medium ${c.severity === 'warning' ? 'bg-amber-100 text-amber-800' : 'bg-red-100 text-red-700'}`}>
          {CHECK_LABELS[c.name] ?? c.name}
        </span>
      ))}
    </div>
  )
}

export function CheckRow({ check }: { check: Check }) {
  const icon = check.passed ? '✓' : check.severity === 'warning' ? '!' : '✕'
  const color = check.passed ? 'bg-emerald-100 text-emerald-700' : check.severity === 'warning' ? 'bg-amber-100 text-amber-800' : 'bg-red-100 text-red-700'
  return (
    <li className="flex gap-3 py-2.5">
      <span className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold ${color}`}>{icon}</span>
      <div className="min-w-0">
        <div className="text-sm font-medium text-slate-800">{CHECK_LABELS[check.name] ?? check.name}</div>
        <div className="text-sm text-slate-500">{check.detail}</div>
      </div>
    </li>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex gap-2">{actions}</div>}
    </div>
  )
}

export function Loading() {
  return <div className="flex h-40 items-center justify-center text-sm text-slate-400">Loading...</div>
}

export function ErrorNote({ message }: { message: string }) {
  return <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{message}</div>
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="card p-5">
      <div className="text-sm font-medium text-slate-500">{label}</div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  )
}
