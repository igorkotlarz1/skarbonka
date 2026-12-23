// TanStack Query hooks: they cache server data and refetch it after every change.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  api,
  type Allocation,
  type AllocationPatch,
  type BulkChange,
  type BulkResult,
  type Category,
  type Dashboard,
  type LinkPayments,
  type PatchResult,
  type RefundCandidate,
  type RuleSpec,
  type Settlement,
  type SettlementCreate,
  type SettlementListItem,
  type SettlementSummary,
  type SplitIn,
  type Transaction,
  type TransactionPage,
} from './client'

export type TransactionQuery = {
  date_from?: string
  date_to?: string
  category?: string
  merchant?: string
  personal?: boolean
  needs_review?: boolean
  q?: string
  page: number
  page_size: number
}

export function useTransactions(query: TransactionQuery) {
  return useQuery({
    queryKey: ['transactions', query],
    queryFn: () => api.get<TransactionPage>('/transactions', query),
    placeholderData: keepPreviousData, // keep the old page on screen while the next one loads
  })
}

export function useCategories() {
  return useQuery({
    queryKey: ['categories'],
    queryFn: () => api.get<Category[]>('/categories'),
    staleTime: Infinity, // categories change only with `skarbonka seed`
  })
}

export function usePatchAllocation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: AllocationPatch }) =>
      api.patch<PatchResult>(`/allocations/${id}`, patch),
    onSuccess: () => client.invalidateQueries({ queryKey: ['transactions'] }),
  })
}

export function useBulkChange() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (change: BulkChange) => api.post<BulkResult>('/allocations/bulk', change),
    onSuccess: () => client.invalidateQueries({ queryKey: ['transactions'] }),
  })
}

export function useAcceptSuggestion() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, remember }: { id: number; remember: boolean }) =>
      api.post<Allocation>(`/allocations/${id}/accept`, { remember_for_merchant: remember }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['transactions'] }),
  })
}

export function useSplit() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, split }: { id: number; split: SplitIn }) =>
      api.put<Transaction>(`/transactions/${id}/splits`, split),
    onSuccess: () => client.invalidateQueries({ queryKey: ['transactions'] }),
  })
}

export function useCreateRule() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (rule: RuleSpec) => api.post<unknown>('/rules', rule),
    onSuccess: () => client.invalidateQueries({ queryKey: ['transactions'] }),
  })
}

// Settlements (M9). Any change to a settlement can lock or unlock transactions, so the
// transaction list is refetched too.
function useSettlementMutation<In, Out>(fn: (input: In) => Promise<Out>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['settlements'] })
      void client.invalidateQueries({ queryKey: ['transactions'] })
    },
  })
}

export function useSettlements() {
  return useQuery({
    queryKey: ['settlements', 'list'],
    queryFn: () => api.get<SettlementListItem[]>('/settlements'),
  })
}

export function useSettlementPreview(periodEnd: string, periodStart?: string) {
  return useQuery({
    queryKey: ['settlements', 'preview', periodStart, periodEnd],
    queryFn: () =>
      api.get<SettlementSummary>('/settlements/preview', {
        period_start: periodStart,
        period_end: periodEnd,
      }),
    enabled: periodEnd !== '',
    placeholderData: keepPreviousData,
  })
}

export function useSettlement(id: number) {
  return useQuery({
    queryKey: ['settlements', 'detail', id],
    queryFn: () => api.get<Settlement>(`/settlements/${id}`),
  })
}

export function useRefundCandidates(id: number, enabled: boolean) {
  return useQuery({
    queryKey: ['settlements', 'candidates', id],
    queryFn: () => api.get<RefundCandidate[]>(`/settlements/${id}/refund-candidates`),
    enabled,
  })
}

export const useCreateSettlement = () =>
  useSettlementMutation((body: SettlementCreate) => api.post<Settlement>('/settlements', body))

export const useSendSettlement = () =>
  useSettlementMutation((id: number) => api.post<Settlement>(`/settlements/${id}/send`, {}))

export const useReopenSettlement = () =>
  useSettlementMutation((id: number) => api.post<Settlement>(`/settlements/${id}/reopen`, {}))

export const useGmailDraft = () =>
  useSettlementMutation((id: number) =>
    api.post<Settlement>(`/settlements/${id}/gmail-draft`, {}),
  )

export const useDeleteSettlement = () =>
  useSettlementMutation((id: number) => api.delete<void>(`/settlements/${id}`))

export const useLinkPayments = () =>
  useSettlementMutation(({ id, body }: { id: number; body: LinkPayments }) =>
    api.post<Settlement>(`/settlements/${id}/payments`, body),
  )

export type DashboardView = 'settlements' | 'mine'

export function useDashboard(view: DashboardView, from: string, to: string) {
  return useQuery({
    queryKey: ['dashboard', view, from, to],
    queryFn: () => api.get<Dashboard>('/dashboard', { view, date_from: from, date_to: to }),
    placeholderData: keepPreviousData,
  })
}
