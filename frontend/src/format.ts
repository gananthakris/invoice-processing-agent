const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

export const money = (v: string | number, currency = 'USD') =>
  currency === 'USD' ? usd.format(Number(v)) : `${currency} ${Number(v).toFixed(2)}`

export const date = (iso: string | null | undefined) =>
  iso ? new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : '-'

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

export const label = (s: string) => s.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())

export const CHECK_LABELS: Record<string, string> = {
  line_item_math: 'Line math',
  subtotal: 'Subtotal',
  tax: 'Tax',
  grand_total: 'Grand total',
  dates: 'Dates',
  duplicate: 'Duplicate',
  vendor_master: 'Vendor',
  purchase_order: 'Purchase order',
  line_items_present: 'Line items',
}
