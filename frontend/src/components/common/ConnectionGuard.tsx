'use client'

import { useEffect, useState, useCallback, useRef } from 'react'
import { usePathname } from 'next/navigation'
import { ConnectionError } from '@/lib/types/config'
import { ConnectionErrorOverlay } from '@/components/errors/ConnectionErrorOverlay'
import { getConfig, resetConfig } from '@/lib/config'

interface ConnectionGuardProps {
  children: React.ReactNode
}

export function ConnectionGuard({ children }: ConnectionGuardProps) {
  const pathname = usePathname()
  const isLanding = pathname === '/'
  const [error, setError] = useState<ConnectionError | null>(null)
  const isCheckingRef = useRef(false)

  const checkConnection = useCallback(async (refresh = false) => {
    if (isCheckingRef.current) {
      return
    }

    isCheckingRef.current = true

    try {
      if (refresh) resetConfig()
      const config = await getConfig()

      if (config.dbStatus === 'offline') {
        setError({
          type: 'database-offline',
          details: {
            message: 'Database is offline',
            attemptedUrl: config.apiUrl,
          },
        })
        return
      }

      setError(null)
    } catch (err) {
      const errorMessage = err instanceof Error ? err.message : 'Unknown error'
      const attemptedUrl =
        typeof window !== 'undefined'
          ? `${window.location.origin}/api/config`
          : undefined

      const apiError: ConnectionError = {
        type: 'api-unreachable',
        details: {
          message: 'Unable to connect to API',
          technicalMessage: errorMessage,
          stack: err instanceof Error ? err.stack : undefined,
          attemptedUrl,
        },
      }
      setError(apiError)
    } finally {
      isCheckingRef.current = false
    }
  }, []) // Empty dependency array - stable callback

  useEffect(() => {
    if (isLanding) return
    const timeout = window.setTimeout(() => {
      void checkConnection()
    }, 0)
    return () => window.clearTimeout(timeout)
  }, [checkConnection, isLanding])

  useEffect(() => {
    if (isLanding) return
    const handleKeyPress = (e: KeyboardEvent) => {
      if (error && (e.key === 'r' || e.key === 'R')) {
        e.preventDefault()
        void checkConnection(true)
      }
    }

    window.addEventListener('keydown', handleKeyPress)
    return () => window.removeEventListener('keydown', handleKeyPress)
  }, [error, checkConnection, isLanding])

  if (isLanding) {
    return <>{children}</>
  }

  if (error) {
    return (
      <ConnectionErrorOverlay
        error={error}
        onRetry={() => {
          void checkConnection(true)
        }}
      />
    )
  }

  return <>{children}</>
}
