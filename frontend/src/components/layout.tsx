import { Link, Outlet } from '@tanstack/react-router'

import { ThemeToggle } from '@/components/theme-toggle'

export function Layout() {
  return (
    <div className="min-h-svh bg-background text-foreground">
      <header className="border-b">
        <div className="mx-auto flex min-h-14 max-w-7xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2 sm:py-0">
          <Link to="/pulpit" className="font-heading text-lg font-semibold">
            🐷 Skarbonka
          </Link>
          <nav className="order-last flex w-full gap-4 text-sm sm:order-none sm:w-auto">
            <Link
              to="/pulpit"
              className="text-muted-foreground hover:text-foreground"
              activeProps={{ className: 'text-foreground font-medium' }}
            >
              Pulpit
            </Link>
            <Link
              to="/transakcje"
              className="text-muted-foreground hover:text-foreground"
              activeProps={{ className: 'text-foreground font-medium' }}
            >
              Transakcje
            </Link>
            <Link
              to="/przeglad"
              className="text-muted-foreground hover:text-foreground"
              activeProps={{ className: 'text-foreground font-medium' }}
            >
              Przegląd
            </Link>
            <Link
              to="/rozliczenia"
              className="text-muted-foreground hover:text-foreground"
              activeProps={{ className: 'text-foreground font-medium' }}
            >
              Rozliczenia
            </Link>
          </nav>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
