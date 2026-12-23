// The start page (M12): tiles and category charts for a period, in two views.
import { Link, useNavigate } from '@tanstack/react-router'
import {
  ArrowDownRightIcon,
  ArrowUpRightIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  HourglassIcon,
  ListChecksIcon,
  MinusIcon,
  WalletIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'

import type { CategorySum, Dashboard } from '@/api/client'
import { type DashboardView, useCategories, useDashboard } from '@/api/hooks'
import { Chart } from '@/components/chart'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { chartTheme } from '@/lib/chart-colors'
import { formatAmount, formatDate, isNegative } from '@/lib/format'
import { monthName, monthOf, today } from '@/lib/period'
import { useDark } from '@/lib/use-dark'
import { cn } from '@/lib/utils'
import { dashboardRoute } from '@/router'

const NO_CATEGORY = 'Bez kategorii'
const VIEWS: { value: DashboardView; label: string; hint: string }[] = [
  { value: 'settlements', label: 'Rozliczenia', hint: 'Bez wydatków osobistych' },
  { value: 'mine', label: 'Moje wydatki', hint: 'Wszystko, razem z osobistymi' },
]

export function DashboardPage() {
  const search = dashboardRoute.useSearch()
  const navigate = useNavigate({ from: dashboardRoute.fullPath })
  const month = monthOf(today())
  const view = search.view ?? 'settlements'
  const from = search.from ?? month.from
  const to = search.to ?? month.to
  const valid = from <= to
  const data = useDashboard(view, from, valid ? to : from)
  const d = data.data

  const setPeriod = (period: { from: string; to: string }) =>
    void navigate({ search: (s) => ({ ...s, ...period }) })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <div>
          <h1 className="font-heading text-2xl font-semibold capitalize">
            {monthName(from, to) ?? `${formatDate(from)} – ${formatDate(to)}`}
          </h1>
          <p className="text-sm text-muted-foreground">
            {VIEWS.find((v) => v.value === view)?.hint}, bez przelewów własnych
          </p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-3 sm:ml-auto sm:w-auto">
          <div className="inline-flex rounded-lg bg-muted p-1" role="group" aria-label="Widok">
            {VIEWS.map((v) => (
              <button
                key={v.value}
                type="button"
                aria-pressed={view === v.value}
                className={cn(
                  'rounded-md px-3 py-1 text-sm text-muted-foreground transition-colors',
                  view === v.value && 'bg-background font-medium text-foreground shadow-sm',
                )}
                onClick={() =>
                  void navigate({
                    search: (s) => ({ ...s, view: v.value === 'mine' ? 'mine' : undefined }),
                  })
                }
              >
                {v.label}
              </button>
            ))}
          </div>
          <div className="flex w-full items-center gap-1 sm:w-auto">
            <Button
              variant="outline"
              size="icon"
              aria-label="Poprzedni miesiąc"
              onClick={() => setPeriod(monthOf(from, -1))}
            >
              <ChevronLeftIcon />
            </Button>
            <Input
              type="date"
              aria-label="Od"
              className="min-w-0 flex-1 sm:w-38 sm:flex-none"
              value={from}
              onChange={(e) => e.target.value && setPeriod({ from: e.target.value, to })}
            />
            <Input
              type="date"
              aria-label="Do"
              className="min-w-0 flex-1 sm:w-38 sm:flex-none"
              value={to}
              onChange={(e) => e.target.value && setPeriod({ from, to: e.target.value })}
            />
            <Button
              variant="outline"
              size="icon"
              aria-label="Następny miesiąc"
              onClick={() => setPeriod(monthOf(from, 1))}
            >
              <ChevronRightIcon />
            </Button>
          </div>
        </div>
      </div>

      {!valid && <p className="text-sm text-destructive">Data „od” jest po dacie „do”.</p>}
      {data.error && <p className="text-sm text-destructive">{data.error.message}</p>}
      {data.isPending && <p className="text-sm text-muted-foreground">Liczę…</p>}
      {d && valid && (
        <div className={cn('space-y-6 transition-opacity', data.isPlaceholderData && 'opacity-60')}>
          <Tiles d={d} />
          <Categories d={d} view={view} />
        </div>
      )}
    </div>
  )
}

function Tile(props: { title: string; value: ReactNode; note: ReactNode; icon: ReactNode }) {
  return (
    <div className="h-full rounded-xl border bg-card p-4">
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        {props.title}
        <span className="[&_svg]:size-4">{props.icon}</span>
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight">{props.value}</div>
      <div className="mt-1 text-xs text-muted-foreground">{props.note}</div>
    </div>
  )
}

function Tiles({ d }: { d: Dashboard }) {
  const down = isNegative(d.change)
  const flat = !down && Number(d.change) === 0
  // Against an empty period a rise or fall is not good or bad news.
  const neutral = flat || Number(d.total) === 0 || Number(d.previous_total) === 0
  const Arrow = flat ? MinusIcon : down ? ArrowDownRightIcon : ArrowUpRightIcon
  const previous = `${formatDate(d.previous_from)} – ${formatDate(d.previous_to)}`
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Tile
        title="Suma okresu"
        icon={<WalletIcon />}
        value={formatAmount(d.total)}
        note={`Poprzednio ${formatAmount(d.previous_total)}`}
      />
      <Tile
        title="Zmiana"
        icon={<Arrow />}
        value={
          <span
            className={cn(
              !neutral && (down ? 'text-emerald-700 dark:text-emerald-400' : 'text-destructive'),
            )}
          >
            {!down && !flat && '+'}
            {formatAmount(d.change)}
          </span>
        }
        note={
          d.change_percent === null
            ? `Brak wydatków w okresie ${previous}`
            : `${isNegative(d.change_percent) ? '−' : '+'}${d.change_percent.replace('-', '').replace('.', ',')}% względem ${previous}`
        }
      />
      <Link
        to="/transakcje"
        search={{ from: d.date_from, to: d.date_to, review: true }}
        className="rounded-xl transition-shadow hover:shadow-md"
      >
        <Tile
          title="Do przejrzenia"
          icon={<ListChecksIcon />}
          value={d.needs_review}
          note={d.needs_review > 0 ? 'Transakcje bez kategorii. Otwórz listę' : 'Wszystko opisane'}
        />
      </Link>
      <Link to="/rozliczenia" className="rounded-xl transition-shadow hover:shadow-md">
        <Tile
          title="Czeka na zwrot"
          icon={<HourglassIcon />}
          value={formatAmount(d.awaiting_refund)}
          note="Wysłane rozliczenia, wszystkie okresy"
        />
      </Link>
    </div>
  )
}

const escape = (s: string) =>
  s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

function Categories({ d, view }: { d: Dashboard; view: DashboardView }) {
  const dark = useDark()
  const theme = chartTheme(dark)
  const categories = useCategories()
  const navigate = useNavigate()

  // Colour follows the category: its place among the top-level ones, never its rank.
  const slots = (categories.data ?? [])
    .filter((c) => !c.parent && !c.excluded_from_settlement)
    .map((c) => c.path)
    .sort()
  const colour = (c: CategorySum) =>
    (c.name ? theme.series[slots.indexOf(c.name)] : undefined) ?? theme.none
  const name = (c: CategorySum) => c.name ?? NO_CATEGORY

  const open = (c: CategorySum) =>
    void navigate({
      to: '/transakcje',
      search: {
        from: d.date_from,
        to: d.date_to,
        // The list cannot filter by "no category"; "needs review" is the same set.
        ...(c.name ? { category: c.name } : { review: true }),
        ...(view === 'settlements' ? { personal: false } : {}),
      },
    })

  const rows = d.categories
  const slices = rows.filter((c) => Number(c.total) > 0)
  const total = Number(d.total)
  const share = (c: CategorySum) => (total > 0 ? Math.round((Number(c.total) / total) * 100) : 0)

  // Nothing to draw, even if the previous period had spending (the tiles say so).
  if (rows.every((c) => Number(c.total) === 0)) {
    return (
      <div className="rounded-xl border bg-card p-10 text-center">
        <p className="font-medium">Brak wydatków w tym okresie</p>
        <p className="mt-1 text-sm text-muted-foreground">
          Wybierz inny miesiąc strzałkami albo zaimportuj nowszy plik CSV.
        </p>
      </div>
    )
  }

  // Numbers here only size the marks; every printed amount comes from the server's string.
  const tooltip = (c: CategorySum) =>
    `<b>${escape(name(c))}</b><br>Teraz: ${formatAmount(c.total)}<br>Poprzednio: ${formatAmount(c.previous_total)}`
  const tooltipStyle = {
    backgroundColor: theme.surface,
    borderColor: theme.grid,
    textStyle: { color: theme.text },
  }
  const donut = {
    tooltip: { ...tooltipStyle, formatter: (p: { dataIndex: number }) => tooltip(slices[p.dataIndex]!) },
    series: [
      {
        type: 'pie',
        radius: ['62%', '92%'],
        label: { show: false },
        itemStyle: { borderColor: theme.surface, borderWidth: 2, borderRadius: 4 },
        cursor: 'pointer',
        data: slices.map((c) => ({
          name: name(c),
          value: Number(c.total),
          itemStyle: { color: colour(c) },
        })),
      },
    ],
  }
  const bars = {
    tooltip: {
      ...tooltipStyle,
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (p: { dataIndex: number }[]) => tooltip(rows[p[0]!.dataIndex]!),
    },
    grid: { left: 0, right: 16, top: 0, bottom: 0, containLabel: true },
    xAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: theme.grid } },
      axisLabel: {
        color: theme.muted,
        hideOverlap: true,
        formatter: (v: number) => v.toLocaleString('pl-PL'),
      },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map(name),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { color: theme.text },
    },
    series: [
      {
        type: 'bar',
        barWidth: 12,
        barGap: '20%',
        cursor: 'pointer',
        data: rows.map((c) => ({
          value: Number(c.total),
          itemStyle: { color: colour(c), borderRadius: [0, 4, 4, 0] },
        })),
      },
      {
        type: 'bar',
        barWidth: 6,
        cursor: 'pointer',
        itemStyle: { color: theme.previous, borderRadius: [0, 3, 3, 0] },
        data: rows.map((c) => Number(c.previous_total)),
      },
    ],
  }

  return (
    <div className="grid gap-4 lg:grid-cols-5">
      <section className="rounded-xl border bg-card p-4 lg:col-span-2">
        <h2 className="font-medium">Udział kategorii</h2>
        <div className="relative mt-3">
          <Chart
            option={donut}
            height={220}
            label="Wykres kołowy udziału kategorii; te same dane są na liście poniżej"
            onPick={(i) => open(slices[i]!)}
          />
          <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
            <div className="text-lg font-semibold">{formatAmount(d.total)}</div>
            <div className="text-xs text-muted-foreground">razem</div>
          </div>
        </div>
        <ul className="mt-3 text-sm">
          {rows.map((c) => (
            <li key={c.category_id ?? 'none'}>
              <button
                type="button"
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-muted"
                onClick={() => open(c)}
              >
                <span className="size-2.5 rounded-sm" style={{ background: colour(c) }} />
                <span className="flex-1">{name(c)}</span>
                <span className="w-10 text-right text-muted-foreground tabular-nums">
                  {share(c)}%
                </span>
                <span className="w-28 text-right tabular-nums">{formatAmount(c.total)}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <section className="rounded-xl border bg-card p-4 lg:col-span-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-medium">Kategorie, teraz i poprzednio</h2>
          <p className="flex items-center gap-2 text-xs text-muted-foreground">
            Kolor: wybrany okres
            <span className="size-2.5 rounded-sm" style={{ background: theme.previous }} />
            poprzedni
          </p>
        </div>
        <div className="mt-3">
          <Chart
            option={bars}
            height={rows.length * 48 + 30}
            label="Wykres słupkowy sum kategorii w tym i poprzednim okresie"
            onPick={(i) => open(rows[i]!)}
          />
        </div>
      </section>
    </div>
  )
}
