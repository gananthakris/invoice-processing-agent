export type Role = 'clerk' | 'manager'
export interface User { username: string; name: string; role: Role }

export interface LineItem { description: string; quantity: string; unit_price: string; amount: string }
export interface Invoice {
  vendor_name: string; invoice_number: string; invoice_date: string; due_date: string | null
  po_number: string | null; currency: string; line_items: LineItem[]
  subtotal: string; tax_rate: string | null; tax: string; total: string
}
export interface Check { name: string; passed: boolean; severity: 'error' | 'warning'; detail: string }
export interface Decision {
  status: 'auto_approved' | 'needs_review'; reasons: string[]; summary: string
  decided_by: 'agent' | 'rules'; guardrail_override: boolean
}
export interface TraceStep { tool: string; input: Record<string, unknown>; output: string }
export type Status = 'auto_approved' | 'pending_review' | 'pending_manager' | 'approved' | 'rejected' | 'correction_requested'
export interface InvoiceResult {
  id: number; source: string; extracted_by: 'llm' | 'rules'; vendor_id: string | null
  invoice: Invoice; checks: Check[]; decision: Decision; agent_trace: TraceStep[]
  status: Status; received_at: string
}
export interface AuditEntry { id: number; invoice_id: number | null; at: string; actor: string; action: string; detail: string }
export interface Metrics {
  total: number; by_status: Partial<Record<Status, number>>; touchless_rate: number
  open_count: number; open_amount: string; approved_amount: string
  exceptions: { check: string; count: number }[]
  daily: { date: string; auto: number; review: number }[]
  llm_calls_today: number
}
export interface Settings {
  auto_approve_limit: string; clerk_approval_limit: string; po_required_above: string
  duplicate_window_days: number; amount_tolerance: string
}
export interface Config {
  company: string; ai_enabled: boolean; model: string | null; ai_calls_left_today: number
  demo: boolean; demo_users: User[]; demo_password: string | null
}
export interface Vendor { vendor_id: string; name: string; status: string; payment_terms: string; category?: string; block_reason?: string }
export interface PurchaseOrder {
  po_number: string; vendor_id: string; status: string; amount: string
  invoiced_to_date: string; remaining: string; description?: string
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { credentials: 'same-origin', ...init })
  if (!res.ok) {
    let message = res.statusText
    try {
      const body = await res.json()
      message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* not JSON */ }
    if (res.status === 401 && !path.endsWith('/login')) window.dispatchEvent(new Event('auth:expired'))
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

export const api = {
  config: () => request<Config>('/api/config'),
  me: () => request<User>('/api/auth/me'),
  login: (username: string, password: string) => request<User>('/api/auth/login', json('POST', { username, password })),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  metrics: () => request<Metrics>('/api/metrics'),
  invoices: (status?: string) => request<InvoiceResult[]>(`/api/invoices${status ? `?status=${status}` : ''}`),
  invoice: (id: number) => request<InvoiceResult>(`/api/invoices/${id}`),
  invoiceAudit: (id: number) => request<AuditEntry[]>(`/api/invoices/${id}/audit`),
  review: (id: number, action: string, note: string) => request<InvoiceResult>(`/api/approvals/${id}`, json('POST', { action, note })),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<InvoiceResult>('/api/invoices', { method: 'POST', body: form })
  },
  trySamples: () => request<string[]>('/api/try-samples'),
  vendors: () => request<Vendor[]>('/api/erp/vendors'),
  purchaseOrders: () => request<PurchaseOrder[]>('/api/erp/purchase-orders'),
  settings: () => request<Settings>('/api/settings'),
  saveSettings: (s: Settings) => request<Settings>('/api/settings', json('PUT', s)),
  audit: () => request<AuditEntry[]>('/api/audit'),
  resetDemo: () => request<{ invoices: number }>('/api/demo/reset', { method: 'POST' }),
}
