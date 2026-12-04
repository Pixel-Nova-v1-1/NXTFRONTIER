'use client'

import { useAuth } from '@/lib/hooks/use-auth'
import { useRouter } from 'next/navigation'
import { useEffect } from 'react'
import { ErrorBoundary } from '@/components/common/ErrorBoundary'
import { CommandPalette } from '@/components/common/CommandPalette'
import { AppShell } from '@/components/layout/AppShell'

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const { isAuthenticated, isLoading } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (!isLoading) {
      if (!isAuthenticated) {
        const currentPath = window.location.pathname + window.location.search
        sessionStorage.setItem('redirectAfterLogin', currentPath)
        router.push('/login')
      }
    }
  }, [isAuthenticated, isLoading, router])

  if (isLoading) return <AppShell pending />

  if (!isAuthenticated) {
    return null
  }

  return (
    <ErrorBoundary>
      <AppShell>{children}</AppShell>
      <CommandPalette />
    </ErrorBoundary>
  )
}
