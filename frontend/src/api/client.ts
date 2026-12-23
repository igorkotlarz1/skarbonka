// A small typed wrapper around fetch. The types come from `schema.ts`, which
// `npm run api:types` generates from the backend's OpenAPI schema.
import type { components } from './schema'

type Schemas = components['schemas']
export type Transaction = Schemas['TransactionOut']
export type Allocation = Schemas['AllocationOut']
export type TransactionPage = Schemas['TransactionPage']
export type Category = Schemas['CategoryOut']
export type AllocationPatch = Schemas['AllocationPatch']
export type BulkChange = Schemas['BulkChange']
export type BulkResult = Schemas['BulkResult']
export type PatchResult = Schemas['PatchResult']
export type RuleSuggestion = Schemas['RuleSuggestion']
export type RuleSpec = Schemas['RuleSpec-Output'] // a suggestion's rule, posted back as is
export type SplitIn = Schemas['SplitIn']
export type SettlementSummary = Schemas['SummaryOut']
export type Settlement = Schemas['SettlementOut']
export type SettlementListItem = Schemas['SettlementListItem']
export type SettlementCreate = Schemas['CreateIn']
export type RefundCandidate = Schemas['CandidateOut']
export type LinkPayments = Schemas['LinkIn']
export type Dashboard = Schemas['DashboardOut']
export type CategorySum = Schemas['CategorySumOut']

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Query = Record<string, string | number | boolean | undefined>

function url(path: string, query?: Query): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== '') params.set(key, String(value))
  }
  const search = params.toString()
  return search ? `${path}?${search}` : path
}

async function request<T>(method: string, path: string, body?: unknown, query?: Query): Promise<T> {
  const response = await fetch(url(path, query), {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    let detail = response.statusText
    try {
      const payload: unknown = await response.json()
      if (payload && typeof payload === 'object' && 'detail' in payload) {
        detail = typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail)
      }
    } catch {
      // The body was not JSON; the status text is enough.
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>('GET', path, undefined, query),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  post: <T>(path: string, body: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  delete: <T>(path: string) => request<T>('DELETE', path),
}
