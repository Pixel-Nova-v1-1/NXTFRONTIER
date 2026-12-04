'use client'

import { useEffect, useState, useCallback } from 'react'
import { useRouter } from 'next/navigation'
import {
  BookOpen,
  BotMessageSquare,
  CheckSquare,
  Compass,
  FileText,
  History,
  LayoutDashboard,
  Moon,
  Monitor,
  Network,
  Settings,
  Sun,
} from 'lucide-react'
import {
  CommandDialog,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import { useTheme } from '@/lib/stores/theme-store'
import { useSubjects } from '@/lib/hooks/use-novastudy'

const NAV_ITEMS = [
  { name: 'Dashboard', href: '/dashboard', icon: LayoutDashboard },
  { name: 'My Subjects', href: '/subjects', icon: BookOpen },
  { name: 'Study Materials', href: '/materials', icon: FileText },
  { name: 'AI Tutor', href: '/tutor', icon: BotMessageSquare },
  { name: 'Assessments', href: '/assessments', icon: CheckSquare },
  { name: 'Knowledge Map', href: '/knowledge-map', icon: Network },
  { name: 'Learning Path', href: '/learning-path', icon: Compass },
  { name: 'Learning History', href: '/history', icon: History },
  { name: 'Settings', href: '/settings', icon: Settings },
]

export function CommandPalette() {
  const [open, setOpen] = useState(false)
  const router = useRouter()
  const { setTheme } = useTheme()
  const { data: subjects } = useSubjects()

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.isContentEditable ||
          ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
      ) {
        return
      }
      if (e.key === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        setOpen((prev) => !prev)
      }
    }
    document.addEventListener('keydown', down, true)
    return () => document.removeEventListener('keydown', down, true)
  }, [])

  const navigate = useCallback(
    (href: string) => {
      setOpen(false)
      router.push(href)
    },
    [router]
  )

  return (
    <CommandDialog
      open={open}
      onOpenChange={setOpen}
      title="Quick Navigation"
      description="Jump to any Nova Study page or subject"
      className="sm:max-w-lg"
    >
      <CommandInput placeholder="Jump to page or subject..." />
      <CommandList>
        <CommandGroup heading="Workspace">
          {NAV_ITEMS.map((item) => (
            <CommandItem key={item.href} onSelect={() => navigate(item.href)}>
              <item.icon className="h-4 w-4" />
              <span>{item.name}</span>
            </CommandItem>
          ))}
        </CommandGroup>
        {subjects && subjects.length > 0 && (
          <CommandGroup heading="Subjects">
            {subjects.map((sub) => (
              <CommandItem
                key={sub.id}
                onSelect={() => navigate(`/subjects/${sub.id}`)}
              >
                <BookOpen className="h-4 w-4" />
                <span>{sub.name}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        <CommandGroup heading="Appearance">
          <CommandItem onSelect={() => { setOpen(false); setTheme('light') }}>
            <Sun className="h-4 w-4" />
            <span>Light theme</span>
          </CommandItem>
          <CommandItem onSelect={() => { setOpen(false); setTheme('dark') }}>
            <Moon className="h-4 w-4" />
            <span>Dark theme</span>
          </CommandItem>
          <CommandItem onSelect={() => { setOpen(false); setTheme('system') }}>
            <Monitor className="h-4 w-4" />
            <span>System theme</span>
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
