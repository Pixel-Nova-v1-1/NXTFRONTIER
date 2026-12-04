'use client'

import { useState } from 'react'
import { Menu } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { NovaLogo } from '@/components/common/NovaLogo'
import { AppSidebar } from './AppSidebar'

export function AppShell({ children, pending = false }: { children?: React.ReactNode; pending?: boolean }) {
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      {pending ? (
        <aside className="hidden w-64 shrink-0 border-r bg-card p-4 md:block"><NovaLogo /></aside>
      ) : <AppSidebar
        mobileOpen={mobileOpen}
        onCloseMobile={mobileOpen ? () => setMobileOpen(false) : undefined}
      />}
      <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
        <header className="flex md:hidden items-center justify-between h-14 px-4 border-b border-border bg-card shrink-0">
          <NovaLogo />
          {!pending && <Button
            variant="ghost"
            size="icon"
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
          >
            <Menu className="h-5 w-5" />
          </Button>}
        </header>
        <main className="flex-1 overflow-y-auto" aria-busy={pending}>
          {pending ? <p role="status" className="p-6 text-sm text-muted-foreground">Opening your workspace…</p> : children}
        </main>
      </div>
    </div>
  )
}
