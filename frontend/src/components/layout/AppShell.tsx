'use client'

import { useState } from 'react'
import { Menu } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { NovaLogo } from '@/components/common/NovaLogo'
import { AppSidebar } from './AppSidebar'

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar
        mobileOpen={mobileOpen}
        onCloseMobile={mobileOpen ? () => setMobileOpen(false) : undefined}
      />
      <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
        <header className="flex md:hidden items-center justify-between h-14 px-4 border-b border-border bg-card shrink-0">
          <NovaLogo />
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
          >
            <Menu className="h-5 w-5" />
          </Button>
        </header>
        <main className="flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  )
}
