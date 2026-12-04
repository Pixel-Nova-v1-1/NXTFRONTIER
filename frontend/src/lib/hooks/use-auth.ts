'use client'

import { useAuthStore } from '@/lib/stores/auth-store'
import { useRouter } from 'next/navigation'
import { useEffect } from 'react'

let initialization: Promise<void> | undefined

function initializeAuth() {
  initialization ??= (async () => {
    const { checkAuthRequired, checkAuth } = useAuthStore.getState()
    try {
      if (await checkAuthRequired()) await checkAuth()
    } catch {
      // The store reports connection errors to the sign-in form.
    } finally {
      useAuthStore.setState({ authInitialized: true })
    }
  })()
}

export function useAuth() {
  const router = useRouter()
  const {
    isAuthenticated,
    isLoading,
    user,
    login,
    loginWithEmail,
    signupWithEmail,
    logout,
    error,
    hasHydrated,
    authInitialized,
    authMode,
  } = useAuthStore()

  useEffect(() => {
    if (hasHydrated && !authInitialized) initializeAuth()
  }, [hasHydrated, authInitialized])

  const handleLogout = async () => {
    try {
      await logout()
    } finally {
      router.push('/login')
    }
  }

  return {
    isAuthenticated,
    isLoading: isLoading || !hasHydrated || !authInitialized,
    authInitialized,
    user,
    authMode,
    error,
    login,
    loginWithEmail,
    signupWithEmail,
    logout: handleLogout,
  }
}
