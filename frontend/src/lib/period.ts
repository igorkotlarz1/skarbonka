// Calendar arithmetic on ISO dates, in UTC so no time zone can shift a day.
const iso = (d: Date) => d.toISOString().slice(0, 10)

/** Today in Europe/Warsaw, as the backend counts days. */
export function today(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Warsaw' }).format(new Date())
}

/** The whole month `offset` months from the month of `day`. */
export function monthOf(day: string, offset = 0): { from: string; to: string } {
  const year = Number(day.slice(0, 4))
  const month = Number(day.slice(5, 7))
  return {
    from: iso(new Date(Date.UTC(year, month - 1 + offset, 1))),
    to: iso(new Date(Date.UTC(year, month + offset, 0))),
  }
}

/** "grudzień 2026" for a whole month, otherwise null. */
export function monthName(from: string, to: string): string | null {
  const month = monthOf(from)
  if (month.from !== from || month.to !== to) return null
  return new Intl.DateTimeFormat('pl-PL', {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(from))
}
