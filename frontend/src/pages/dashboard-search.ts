// The dashboard's view and period live in the URL, so a view can be bookmarked.
import type { DashboardView } from '@/api/hooks'

export type DashboardSearch = { view?: DashboardView; from?: string; to?: string }

const isoDate = (v: unknown) =>
  typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(Date.parse(v))
    ? v
    : undefined

export function parseDashboardSearch(raw: Record<string, unknown>): DashboardSearch {
  return {
    view: raw.view === 'mine' ? 'mine' : undefined,
    from: isoDate(raw.from),
    to: isoDate(raw.to),
  }
}
