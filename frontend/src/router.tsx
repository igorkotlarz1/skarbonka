// Code-based routes. Filters live in the URL (search params), so a filtered view can be
// bookmarked and survives a page refresh.
import { createRootRoute, createRoute, createRouter, redirect } from '@tanstack/react-router'

import { Layout } from '@/components/layout'
import { DashboardPage } from '@/pages/dashboard'
import { parseDashboardSearch } from '@/pages/dashboard-search'
import { ReviewPage } from '@/pages/review'
import { SettlementPage, SettlementsPage } from '@/pages/settlements'
import { parseTransactionSearch } from '@/pages/transaction-search'
import { TransactionsPage } from '@/pages/transactions'

const rootRoute = createRootRoute({ component: Layout })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  beforeLoad: () => {
    throw redirect({ to: '/pulpit' })
  },
})

export const dashboardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/pulpit',
  validateSearch: parseDashboardSearch,
  component: DashboardPage,
})

export const transactionsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/transakcje',
  validateSearch: parseTransactionSearch,
  component: TransactionsPage,
})

const reviewRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/przeglad',
  component: ReviewPage,
})

const settlementsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/rozliczenia',
  component: SettlementsPage,
})

const settlementRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/rozliczenia/$id',
  component: function SettlementRoute() {
    const { id } = settlementRoute.useParams()
    return <SettlementPage key={id} id={Number(id)} />
  },
})

export const router = createRouter({
  routeTree: rootRoute.addChildren([
    indexRoute,
    dashboardRoute,
    transactionsRoute,
    reviewRoute,
    settlementsRoute,
    settlementRoute,
  ]),
})

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
