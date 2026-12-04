import axios from 'axios'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import apiClient from '@/lib/api/client'
import { getApiUrl } from '@/lib/config'
import { getSupabaseBrowserClient } from '@/lib/supabase'
import { formatApiError } from '@/lib/utils/error-handler'
import { setAuthToken } from '@/lib/auth-token'
import { queryClient } from '@/lib/api/query-client'
import type { SupabaseClient } from '@supabase/supabase-js'

export type AuthMode = 'supabase' | 'password' | 'none'

export interface AuthUser {
  id?: string | null
  email?: string | null
  display_name?: string | null
}

let authStatusRequest: Promise<boolean> | null = null

interface AuthState {
  isAuthenticated: boolean
  token: string | null
  user: AuthUser | null
  isLoading: boolean
  error: string | null
  lastAuthCheck: number | null
  isCheckingAuth: boolean
  hasHydrated: boolean
  authInitialized: boolean
  authRequired: boolean | null
  authMode: AuthMode | null
  setHasHydrated: (state: boolean) => void
  checkAuthRequired: () => Promise<boolean>
  login: (password: string) => Promise<boolean>
  loginWithEmail: (email: string, password: string) => Promise<boolean>
  signupWithEmail: (
    email: string,
    password: string,
    displayName?: string
  ) => Promise<{ ok: boolean; confirmationRequired?: boolean }>
  logout: () => Promise<void>
  checkAuth: () => Promise<boolean>
}

let observedClient: SupabaseClient | null = null

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      isAuthenticated: false,
      token: null,
      user: null,
      isLoading: false,
      error: null,
      lastAuthCheck: null,
      isCheckingAuth: false,
      hasHydrated: false,
      authInitialized: false,
      authRequired: null,
      authMode: null,

      setHasHydrated: (state: boolean) => {
        set({ hasHydrated: state })
      },

      checkAuthRequired: () => {
        if (authStatusRequest) return authStatusRequest

        const request = (async () => {
          try {
            const response = await apiClient.get<{
              auth_enabled?: boolean
              auth_mode?: AuthMode
            }>('/auth/status', {
              headers: { 'Cache-Control': 'no-store' },
            })

            const required = response.data.auth_enabled || false
            const mode: AuthMode = response.data.auth_mode || (required ? 'password' : 'none')
            set({ authRequired: required, authMode: mode })

            if (!required) {
              set({ isAuthenticated: true, token: 'not-required' })
            }

            return required
          } catch (error) {
            console.error('Failed to check auth status:', error)
            if (axios.isAxiosError(error) && !error.response) {
              set({
                error: 'Unable to connect to server. Please check if the API is running.',
                authRequired: null,
              })
            } else {
              set({ authRequired: true })
            }
            throw error
          }
        })()

        const sharedRequest = request.finally(() => {
          if (authStatusRequest === sharedRequest) authStatusRequest = null
        })
        authStatusRequest = sharedRequest
        return sharedRequest
      },

      loginWithEmail: async (email: string, password: string) => {
        set({ isLoading: true, error: null })
        try {
          const sb = await getSupabaseBrowserClient()
          if (sb) {
            const { data, error } = await sb.auth.signInWithPassword({ email, password })
            if (error || !data.session?.access_token) {
              set({
                error: error?.message || 'Invalid email or password.',
                isLoading: false,
                isAuthenticated: false,
                token: null,
                user: null,
              })
              return false
            }
            const meta = (data.user?.user_metadata || {}) as Record<string, unknown>
            set({
              isAuthenticated: true,
              token: data.session.access_token,
              user: {
                id: data.user?.id,
                email: data.user?.email,
                display_name: String(meta.display_name || data.user?.email?.split('@')[0] || 'Student'),
              },
              isLoading: false,
              lastAuthCheck: Date.now(),
              error: null,
            })
            return true
          }

          const apiUrl = await getApiUrl()
          const resp = await fetch(`${apiUrl}/api/auth/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password }),
          })
          const body = await resp.json().catch(() => ({}))
          if (resp.ok && body.access_token) {
            set({
              isAuthenticated: true,
              token: body.access_token,
              user: body.user || { email },
              isLoading: false,
              lastAuthCheck: Date.now(),
              error: null,
            })
            return true
          }
          set({
            error: formatApiError(body, 'Invalid email or password.'),
            isLoading: false,
            isAuthenticated: false,
            token: null,
            user: null,
          })
          return false
        } catch (error) {
          set({
            error: error instanceof Error ? error.message : 'Sign in failed',
            isLoading: false,
            isAuthenticated: false,
            token: null,
            user: null,
          })
          return false
        }
      },

      signupWithEmail: async (email: string, password: string, displayName?: string) => {
        set({ isLoading: true, error: null })
        try {
          const apiUrl = await getApiUrl()
          const resp = await fetch(`${apiUrl}/api/auth/signup`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password, display_name: displayName || undefined }),
          })
          const body = await resp.json().catch(() => ({}))
          if (!resp.ok) {
            set({
              error: formatApiError(body, 'Sign up failed.'),
              isLoading: false,
            })
            return { ok: false }
          }
          if (body.access_token) {
            const sb = await getSupabaseBrowserClient()
            if (sb && body.refresh_token) {
              const { error } = await sb.auth.setSession({
                access_token: body.access_token,
                refresh_token: body.refresh_token,
              })
              if (error) throw error
            }
            set({
              isAuthenticated: true,
              token: body.access_token,
              user: body.user || { email, display_name: displayName },
              isLoading: false,
              lastAuthCheck: Date.now(),
              error: null,
            })
            return { ok: true, confirmationRequired: false }
          }
          set({ isLoading: false, error: null })
          return { ok: true, confirmationRequired: Boolean(body.email_confirmation_required) }
        } catch (error) {
          set({
            error: error instanceof Error ? error.message : 'Sign up failed',
            isLoading: false,
          })
          return { ok: false }
        }
      },

      login: async (password: string) => {
        set({ isLoading: true, error: null })
        try {
          const apiUrl = await getApiUrl()
          const response = await fetch(`${apiUrl}/api/subjects`, {
            method: 'GET',
            headers: {
              Authorization: `Bearer ${password}`,
              'Content-Type': 'application/json',
            },
          })

          if (response.ok) {
            set({
              isAuthenticated: true,
              token: password,
              isLoading: false,
              lastAuthCheck: Date.now(),
              error: null,
            })
            return true
          }

          let errorMessage = 'Authentication failed'
          if (response.status === 401) errorMessage = 'Invalid password. Please try again.'
          else if (response.status === 403) errorMessage = 'Access denied.'
          else if (response.status >= 500) errorMessage = 'Server error. Please try again later.'

          set({
            error: errorMessage,
            isLoading: false,
            isAuthenticated: false,
            token: null,
          })
          return false
        } catch (error) {
          set({
            error: error instanceof Error ? `Network error: ${error.message}` : 'Authentication failed',
            isLoading: false,
            isAuthenticated: false,
            token: null,
          })
          return false
        }
      },

      logout: async () => {
        queryClient.clear()
        set({
          isAuthenticated: false,
          token: null,
          user: null,
          error: null,
          lastAuthCheck: null,
        })
        const sb = await getSupabaseBrowserClient().catch(() => null)
        await sb?.auth.signOut()
      },

      checkAuth: async () => {
        const state = get()
        const { token, lastAuthCheck, isCheckingAuth, isAuthenticated, authMode } = state

        if (isCheckingAuth) return isAuthenticated

        let activeToken = token
        if (authMode === 'supabase') {
          const sb = await getSupabaseBrowserClient()
          if (sb) {
            if (observedClient !== sb) {
              observedClient = sb
              sb.auth.onAuthStateChange((event, session) => {
                if (event === 'TOKEN_REFRESHED' && session) {
                  set({ token: session.access_token })
                } else if (event === 'SIGNED_OUT') {
                  set({ isAuthenticated: false, token: null, user: null, lastAuthCheck: null })
                }
              })
            }
            const { data } = await sb.auth.getSession()
            if (data.session?.access_token) {
              activeToken = data.session.access_token
              if (activeToken !== token) {
                set({ token: activeToken })
              }
            }
          }
        }

        if (!activeToken) return false

        const now = Date.now()
        if (isAuthenticated && lastAuthCheck && now - lastAuthCheck < 30000) {
          return true
        }

        set({ isCheckingAuth: true })
        try {
          const apiUrl = await getApiUrl()
          const endpoint = authMode === 'supabase' ? `${apiUrl}/api/auth/me` : `${apiUrl}/api/subjects`
          const response = await fetch(endpoint, {
            method: 'GET',
            headers: {
              Authorization: `Bearer ${activeToken}`,
              'Content-Type': 'application/json',
            },
          })

          if (response.ok) {
            const data = authMode === 'supabase' ? await response.json().catch(() => null) : null
            set({
              isAuthenticated: true,
              user: data || state.user,
              lastAuthCheck: now,
              isCheckingAuth: false,
            })
            return true
          }

          set({
            isAuthenticated: false,
            token: null,
            user: null,
            lastAuthCheck: null,
            isCheckingAuth: false,
          })
          return false
        } catch {
          set({
            isAuthenticated: false,
            token: null,
            user: null,
            lastAuthCheck: null,
            isCheckingAuth: false,
          })
          return false
        }
      },
    }),
    {
      name: 'auth-storage',
      partialize: (state) => ({
        token: state.authMode === 'supabase' ? state.token : null,
      }),
      merge: (persisted, current) => {
        const saved = persisted as { token?: unknown; authMode?: unknown } | undefined
        const token = typeof saved?.token === 'string' &&
          (saved.authMode === undefined || saved.authMode === 'supabase')
          ? saved.token
          : null
        return { ...current, token }
      },
      onRehydrateStorage: () => (state) => {
        state?.setHasHydrated(true)
      },
    }
  )
)

setAuthToken(useAuthStore.getState().token)
useAuthStore.subscribe((state, previous) => {
  if (state.token !== previous.token) setAuthToken(state.token)
})
