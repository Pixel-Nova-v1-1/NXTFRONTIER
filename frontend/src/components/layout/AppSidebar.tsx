'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import {
  BookOpen,
  BotMessageSquare,
  CheckSquare,
  Compass,
  FileText,
  GitFork,
  GraduationCap,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  ChevronLeft,
  Network,
  Settings,
  X,
} from 'lucide-react'

import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { NovaLogo } from '@/components/common/NovaLogo'
import { ThemeToggle } from '@/components/common/ThemeToggle'
import { useAuth } from '@/lib/hooks/use-auth'
import { useSidebarStore } from '@/lib/stores/sidebar-store'
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip'

import type { LucideIcon } from 'lucide-react'

const NAV_SECTIONS: Array<{
  title: string
  items: Array<{ name: string; href: string; icon: LucideIcon }>
}> = [
  {
    title: 'Overview',
    items: [
      { name: 'Dashboard', href: '/dashboard', icon: LayoutDashboard },
      { name: 'Learning Path', href: '/learning-path', icon: Compass },
    ],
  },
  {
    title: 'Study Workspace',
    items: [
      { name: 'My Subjects', href: '/subjects', icon: BookOpen },
      { name: 'Study Materials', href: '/materials', icon: FileText },
      { name: 'Google Classroom', href: '/classroom', icon: GraduationCap },
      { name: 'AI Tutor', href: '/tutor', icon: BotMessageSquare },
      { name: 'Mind Maps', href: '/mind-map', icon: GitFork },
      { name: 'Assessments', href: '/assessments', icon: CheckSquare },
    ],
  },
  {
    title: 'Progress',
    items: [
      { name: 'Knowledge Map', href: '/knowledge-map', icon: Network },
      { name: 'Learning History', href: '/history', icon: History },
      { name: 'Settings', href: '/settings', icon: Settings },
    ],
  },
]

export function AppSidebar({
  mobileOpen = false,
  onCloseMobile,
}: {
  mobileOpen?: boolean
  onCloseMobile?: () => void
}) {
  const pathname = usePathname()
  const { logout } = useAuth()
  const { isCollapsed, toggleCollapse } = useSidebarStore()

  const activeHref = NAV_SECTIONS.flatMap((s) => s.items)
    .filter((item) => pathname === item.href || pathname?.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0]?.href

  const content = (
    <TooltipProvider delayDuration={0}>
      <aside
        className={cn(
          'app-sidebar flex h-full flex-col border-r border-sidebar-border bg-sidebar transition-all duration-200',
          isCollapsed ? 'w-16' : 'w-64'
        )}
      >
        <div
          className={cn(
            'flex h-16 items-center border-b border-sidebar-border',
            isCollapsed ? 'justify-center px-2' : 'justify-between px-4'
          )}
        >
          {isCollapsed ? (
            <button
              type="button"
              onClick={toggleCollapse}
              title="Expand sidebar"
              className="flex items-center justify-center rounded-md p-1 hover:bg-sidebar-accent"
            >
              <Menu className="h-5 w-5 text-sidebar-foreground" />
            </button>
          ) : (
            <>
              <Link href="/" onClick={onCloseMobile} title="Back to Landing Page">
                <NovaLogo />
              </Link>
              <Button
                variant="ghost"
                size="icon"
                onClick={onCloseMobile || toggleCollapse}
                className="h-8 w-8 text-muted-foreground hover:text-foreground"
                aria-label={onCloseMobile ? 'Close navigation' : 'Collapse sidebar'}
              >
                {onCloseMobile ? <X className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
              </Button>
            </>
          )}
        </div>

        <nav className={cn('flex-1 overflow-y-auto py-4 space-y-5', isCollapsed ? 'px-2' : 'px-3')}>
          {NAV_SECTIONS.map((section) => (
            <div key={section.title} className="space-y-1">
              {!isCollapsed && (
                <p className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  {section.title}
                </p>
              )}
              {section.items.map((item) => {
                const isActive = item.href === activeHref
                const linkButton = (
                  <Button
                    variant="ghost"
                    className={cn(
                      'w-full gap-2.5 text-[13.5px] font-medium sidebar-menu-item',
                      isActive
                        ? 'bg-sidebar-accent text-primary font-semibold border border-border shadow-xs'
                        : 'text-sidebar-foreground/80',
                      isCollapsed ? 'justify-center px-2' : 'justify-start px-3'
                    )}
                  >
                    <item.icon
                      className={cn(
                        'h-4 w-4 shrink-0',
                        isActive ? 'text-primary' : 'text-muted-foreground'
                      )}
                    />
                    {!isCollapsed && <span>{item.name}</span>}
                  </Button>
                )

                if (isCollapsed) {
                  return (
                    <Tooltip key={item.href}>
                      <TooltipTrigger asChild>
                        <Link href={item.href} data-tour={item.href} onClick={onCloseMobile}>
                          {linkButton}
                        </Link>
                      </TooltipTrigger>
                      <TooltipContent side="right">{item.name}</TooltipContent>
                    </Tooltip>
                  )
                }

                return (
                  <Link key={item.href} href={item.href} data-tour={item.href} onClick={onCloseMobile}>
                    {linkButton}
                  </Link>
                )
              })}
            </div>
          ))}
        </nav>

        <div className={cn('border-t border-sidebar-border p-3 space-y-2', isCollapsed && 'px-2')}>
          <ThemeToggle iconOnly={isCollapsed} />
          <Button
            variant="outline"
            className={cn(
              'w-full gap-2 text-muted-foreground hover:text-foreground',
              isCollapsed ? 'justify-center px-2' : 'justify-start'
            )}
            onClick={logout}
            aria-label="Sign out"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {!isCollapsed && <span>Sign out</span>}
          </Button>
        </div>
      </aside>
    </TooltipProvider>
  )

  return (
    <>
      <div className="hidden md:block h-full">{content}</div>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-black/40" onClick={onCloseMobile} />
          <div className="relative z-10 h-full">{content}</div>
        </div>
      )}
    </>
  )
}
