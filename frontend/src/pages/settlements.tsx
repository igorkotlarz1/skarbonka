// Settlements (M9): a preview for a period, drafts, "sent" (locks the transactions) and
// the parents' refund transfer.
import { Link, useNavigate } from '@tanstack/react-router'
import {
  ArrowLeftIcon,
  FileDownIcon,
  LockIcon,
  MailIcon,
  SendIcon,
  Trash2Icon,
  Undo2Icon,
} from 'lucide-react'
import { useState } from 'react'

import type { SettlementSummary } from '@/api/client'
import {
  useCreateSettlement,
  useDeleteSettlement,
  useGmailDraft,
  useLinkPayments,
  useRefundCandidates,
  useReopenSettlement,
  useSendSettlement,
  useSettlement,
  useSettlementPreview,
  useSettlements,
} from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatAmount, formatDate } from '@/lib/format'
import { fromGrosze, toGrosze } from '@/lib/money'
import { cn } from '@/lib/utils'

const STATUS: Record<string, { label: string; variant: 'secondary' | 'outline' | 'default' }> = {
  draft: { label: 'Szkic', variant: 'outline' },
  sent: { label: 'Wysłane', variant: 'secondary' },
  paid: { label: 'Opłacone', variant: 'default' },
}

/** Today in Europe/Warsaw as YYYY-MM-DD. */
function today(): string {
  return new Date().toLocaleDateString('sv-SE', { timeZone: 'Europe/Warsaw' })
}

/** A bank amount as the parents see it: a purchase (-12.30) is 12.30 to refund. */
function toRefund(amount: string): string {
  return fromGrosze(-(toGrosze(amount) ?? 0))
}

function difference(current: string, previous: string): string {
  return fromGrosze((toGrosze(current) ?? 0) - (toGrosze(previous) ?? 0))
}

function StatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, variant: 'outline' as const }
  return <Badge variant={s.variant}>{s.label}</Badge>
}

function ErrorLine({ error }: { error: Error | null | undefined }) {
  if (!error) return null
  return <p className="text-sm text-destructive">{error.message}</p>
}

function SummaryView({ summary }: { summary: SettlementSummary }) {
  const hasPrevious = summary.previous_id !== null
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-8">
        <div>
          <p className="text-sm text-muted-foreground">Do zwrotu</p>
          <p className="font-heading text-3xl font-semibold tabular-nums">
            {formatAmount(summary.total)}
          </p>
        </div>
        {hasPrevious && (
          <div>
            <p className="text-sm text-muted-foreground">Poprzednie rozliczenie</p>
            <p className="text-lg tabular-nums">
              {formatAmount(summary.previous_total)}{' '}
              <span className="text-sm text-muted-foreground">
                ({formatAmount(difference(summary.total, summary.previous_total))})
              </span>
            </p>
          </div>
        )}
        <p className="text-sm text-muted-foreground">
          {formatDate(summary.period_start)} – {formatDate(summary.period_end)} · według daty
          transakcji · {summary.lines.length} pozycji
        </p>
      </div>

      {summary.uncategorized > 0 && (
        <p className="rounded-md border border-destructive/40 p-3 text-sm text-destructive">
          {summary.uncategorized} pozycji nie ma kategorii. Uzupełnij je w{' '}
          <Link to="/przeglad" className="underline">
            przeglądzie
          </Link>
          , zanim oznaczysz rozliczenie jako wysłane.
        </p>
      )}

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Kategoria</TableHead>
            <TableHead className="text-right">Kwota</TableHead>
            {hasPrevious && <TableHead className="text-right">Poprzednio</TableHead>}
          </TableRow>
        </TableHeader>
        <TableBody>
          {summary.categories.map((c) => (
            <TableRow key={c.category ?? '-'}>
              <TableCell>{c.category ?? 'Bez kategorii'}</TableCell>
              <TableCell className="text-right tabular-nums">{formatAmount(c.total)}</TableCell>
              {hasPrevious && (
                <TableCell className="text-right text-muted-foreground tabular-nums">
                  {formatAmount(c.previous_total)}
                </TableCell>
              )}
            </TableRow>
          ))}
        </TableBody>
        <TableFooter>
          <TableRow>
            <TableCell>Suma</TableCell>
            <TableCell className="text-right tabular-nums">{formatAmount(summary.total)}</TableCell>
            {hasPrevious && (
              <TableCell className="text-right tabular-nums">
                {formatAmount(summary.previous_total)}
              </TableCell>
            )}
          </TableRow>
        </TableFooter>
      </Table>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Data</TableHead>
            <TableHead>Sklep</TableHead>
            <TableHead>Kategoria</TableHead>
            <TableHead className="text-right">Do zwrotu</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {summary.lines.map((line) => (
            <TableRow key={line.allocation_id}>
              <TableCell className="whitespace-nowrap tabular-nums">
                {formatDate(line.transaction_date)}
                {line.late && (
                  <Badge variant="outline" className="ml-2" title="Zaksięgowana po wysłaniu jej okresu">
                    spóźniona
                  </Badge>
                )}
              </TableCell>
              <TableCell>{line.merchant ?? (line.counterparty || line.title)}</TableCell>
              <TableCell className={cn(!line.category && 'text-destructive')}>
                {line.category ?? 'Bez kategorii'}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {formatAmount(toRefund(line.amount))}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

export function SettlementsPage() {
  const list = useSettlements()
  const create = useCreateSettlement()
  const navigate = useNavigate()
  const [start, setStart] = useState('')
  const [end, setEnd] = useState(today())
  const preview = useSettlementPreview(end, start || undefined)
  const hasDraft = (list.data ?? []).some((s) => s.status === 'draft')

  const save = () =>
    create.mutate(
      { period_start: start || preview.data?.period_start, period_end: end },
      {
        onSuccess: (s) =>
          void navigate({ to: '/rozliczenia/$id', params: { id: String(s.id) } }),
      },
    )

  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <h1 className="font-heading text-2xl font-semibold">Rozliczenia</h1>
        {list.data?.length === 0 && (
          <p className="text-sm text-muted-foreground">Nie ma jeszcze żadnego rozliczenia.</p>
        )}
        {(list.data?.length ?? 0) > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Okres</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Kwota</TableHead>
                <TableHead className="text-right">Zwrócono</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.data?.map((s) => (
                <TableRow key={s.id}>
                  <TableCell>
                    <Link
                      to="/rozliczenia/$id"
                      params={{ id: String(s.id) }}
                      className="underline-offset-4 hover:underline"
                    >
                      {formatDate(s.period_start)} – {formatDate(s.period_end)}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={s.status} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatAmount(s.total)}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatAmount(s.paid_amount)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        <ErrorLine error={list.error} />
      </section>

      <section className="space-y-4 rounded-lg border p-4">
        <h2 className="font-heading text-lg font-semibold">Nowe rozliczenie</h2>
        <div className="flex flex-wrap items-end gap-4">
          <label className="space-y-1 text-sm">
            <span className="text-muted-foreground">Od</span>
            <Input
              type="date"
              value={start || preview.data?.period_start || ''}
              onChange={(e) => setStart(e.target.value)}
            />
          </label>
          <label className="space-y-1 text-sm">
            <span className="text-muted-foreground">Do</span>
            <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          </label>
          <Button onClick={save} disabled={hasDraft || create.isPending || !preview.data}>
            Zapisz szkic
          </Button>
        </div>
        {hasDraft && (
          <p className="text-sm text-muted-foreground">
            Jest już szkic. Wyślij go albo usuń, zanim zaczniesz kolejny.
          </p>
        )}
        <p className="text-xs text-muted-foreground">
          Domyślnie okres zaczyna się dzień po końcu poprzedniego rozliczenia. Liczą się tylko
          nieprywatne wydatki z ING, których nie ma w innym rozliczeniu.
        </p>
        <ErrorLine error={preview.error ?? create.error} />
        {preview.data && <SummaryView summary={preview.data} />}
      </section>
    </div>
  )
}

function RefundSection({ id, total }: { id: number; total: string }) {
  const candidates = useRefundCandidates(id, true)
  const link = useLinkPayments()
  const [picked, setPicked] = useState<number[]>([])
  const [force, setForce] = useState(false)
  const pickedSum = fromGrosze(
    (candidates.data ?? [])
      .filter((c) => picked.includes(c.transaction_id))
      .reduce((sum, c) => sum + (toGrosze(c.amount) ?? 0), 0),
  )
  const toggle = (transactionId: number) =>
    setPicked((p) =>
      p.includes(transactionId) ? p.filter((x) => x !== transactionId) : [...p, transactionId],
    )

  return (
    <section className="space-y-3 rounded-lg border p-4">
      <h2 className="font-heading text-lg font-semibold">Zwrot od rodziców</h2>
      <p className="text-sm text-muted-foreground">
        Przelew równy {formatAmount(total)} podepnie się sam po imporcie. Tu możesz podpiąć
        przelew o innej kwocie albo kilka przelewów.
      </p>
      {candidates.data?.length === 0 && (
        <p className="text-sm text-muted-foreground">Brak przelewów przychodzących po tym okresie.</p>
      )}
      {(candidates.data?.length ?? 0) > 0 && (
        <Table>
          <TableBody>
            {candidates.data?.map((c) => (
              <TableRow key={c.transaction_id}>
                <TableCell className="w-10">
                  <Checkbox
                    checked={picked.includes(c.transaction_id)}
                    onCheckedChange={() => toggle(c.transaction_id)}
                    aria-label="Podepnij przelew"
                  />
                </TableCell>
                <TableCell className="whitespace-nowrap tabular-nums">
                  {formatDate(c.transaction_date)}
                </TableCell>
                <TableCell>
                  {c.counterparty} <span className="text-muted-foreground">{c.title}</span>
                </TableCell>
                <TableCell>
                  {c.exact ? (
                    <Badge>pasuje</Badge>
                  ) : (
                    c.suggested && <Badge variant="secondary">blisko</Badge>
                  )}
                </TableCell>
                <TableCell className="text-right tabular-nums">{formatAmount(c.amount)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <div className="flex flex-wrap items-center gap-4">
        <Button
          disabled={(picked.length === 0 && !force) || link.isPending}
          onClick={() =>
            link.mutate(
              { id, body: { transaction_ids: picked, mark_paid: force } },
              { onSuccess: () => setPicked([]) },
            )
          }
        >
          Podepnij zaznaczone{picked.length > 0 && ` (${formatAmount(pickedSum)})`}
        </Button>
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={force} onCheckedChange={(v) => setForce(v === true)} />
          Oznacz jako opłacone, nawet jeśli kwota się różni
        </label>
      </div>
      <ErrorLine error={candidates.error ?? link.error} />
    </section>
  )
}

export function SettlementPage({ id }: { id: number }) {
  const settlement = useSettlement(id)
  const send = useSendSettlement()
  const reopen = useReopenSettlement()
  const remove = useDeleteSettlement()
  const draft = useGmailDraft()
  const navigate = useNavigate()
  const s = settlement.data
  const busy = send.isPending || reopen.isPending || remove.isPending || draft.isPending

  return (
    <div className="space-y-6">
      <Link
        to="/rozliczenia"
        className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeftIcon className="size-4" /> Rozliczenia
      </Link>
      <ErrorLine
        error={settlement.error ?? send.error ?? reopen.error ?? remove.error ?? draft.error}
      />
      {s && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-heading text-2xl font-semibold">
              Rozliczenie {formatDate(s.period_start)} – {formatDate(s.period_end)}
            </h1>
            <StatusBadge status={s.status} />
            {s.status !== 'draft' && (
              <span
                className="inline-flex items-center gap-1 text-sm text-muted-foreground"
                title="Transakcje z wysłanego rozliczenia są zablokowane"
              >
                <LockIcon className="size-3.5" /> zablokowane
              </span>
            )}
            <div className="ml-auto flex flex-wrap gap-2">
              {/* Plain links: the browser downloads the file under the server's filename. */}
              <Button variant="outline" asChild>
                <a href={`/settlements/${id}/report.pdf`} download>
                  <FileDownIcon /> PDF
                </a>
              </Button>
              <Button variant="outline" asChild>
                <a href={`/settlements/${id}/report.xlsx`} download>
                  <FileDownIcon /> Excel
                </a>
              </Button>
              {s.status === 'draft' && (
                <>
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      remove.mutate(id, { onSuccess: () => void navigate({ to: '/rozliczenia' }) })
                    }
                  >
                    <Trash2Icon /> Usuń szkic
                  </Button>
                  <Button
                    disabled={busy || s.uncategorized > 0 || s.lines.length === 0}
                    onClick={() => send.mutate(id)}
                  >
                    <SendIcon /> Oznacz jako wysłane
                  </Button>
                </>
              )}
              {s.status !== 'draft' && (
                <Button disabled={busy} onClick={() => draft.mutate(id)}>
                  <MailIcon /> {s.drafted_at ? 'Nowy szkic w Gmailu' : 'Szkic w Gmailu'}
                </Button>
              )}
              {s.status === 'sent' && (
                <Button variant="outline" disabled={busy} onClick={() => reopen.mutate(id)}>
                  <Undo2Icon /> Cofnij do szkicu
                </Button>
              )}
            </div>
          </div>
          {s.status === 'draft' && (
            <p className="text-sm text-muted-foreground">
              Szkic przelicza się na bieżąco. Po oznaczeniu jako wysłane suma się zamraża, a jego
              transakcji nie da się edytować.
            </p>
          )}
          {s.drafted_at && (
            <p className="text-sm">
              Szkic maila do rodziców utworzony{' '}
              {new Date(s.drafted_at).toLocaleString('pl-PL', {
                timeZone: 'Europe/Warsaw',
                dateStyle: 'short',
                timeStyle: 'short',
              })}
              .{' '}
              <a
                className="underline underline-offset-4"
                href="https://mail.google.com/mail/#drafts"
                target="_blank"
                rel="noreferrer"
              >
                Otwórz wersje robocze w Gmailu
              </a>
            </p>
          )}
          {s.payments.length > 0 && (
            <p className="text-sm">
              Zwrócono {formatAmount(s.paid_amount)}:{' '}
              {s.payments
                .map(
                  (p) =>
                    `${formatAmount(p.amount)} (${formatDate(p.transaction_date)}, ${p.matched_by === 'auto' ? 'automatycznie' : 'ręcznie'})`,
                )
                .join(', ')}
            </p>
          )}
          {s.status === 'sent' && <RefundSection id={id} total={s.total} />}
          <SummaryView summary={s} />
        </>
      )}
    </div>
  )
}
