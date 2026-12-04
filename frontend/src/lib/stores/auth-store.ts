import axios from 'axios'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import apiClient from '@/lib/api/client'
import { getApiUrl } from '@/lib/config'
import { getSupabaseBrowserClient } from '@/lib/supabase'

export type AuthMode = 'supabase' | 'password' | 'none'

export interface AuthUser {
  id?: string | null
  email?: string | null
  display_name?: string | null
}

interface AuthState {
  isAuthenticated: boolean
  token: string | null
  user: AuthUser | null
  isLoading: boolean
  error: string | null
  lastAuthCheck: number | null
  isCheckingAuth: boolean
  hasHydrated: boolean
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
  logout: () => void
  checkAuth: () => Promise<boolean>
}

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
      authRequired: null,
      authMode: null,

      setHasHydrated: (state: boolean) => {
        set({ hasHydrated: state })
      },

      checkAuthRequired: async () => {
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
            error: body.detail || 'Invalid email or password.',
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
              error: body.detail || 'Sign up failed.',
              isLoading: false,
            })
            return { ok: false }
          }
          if (body.access_token) {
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

      logout: () => {
        void getSupabaseBrowserClient().then((sb) => sb?.auth.signOut().catch(() => undefined))
        set({
          isAuthenticated: false,
          token: null,
          user: null,
          error: null,
          lastAuthCheck: null,
        })
      },

      checkAuth: async () => {
        const state = get()
        const { token, lastAuthCheck, isCheckingAuth, isAuthenticated, authMode } = state

        if (isCheckingAuth) return isAuthenticated

        let activeToken = token
        if (authMode === 'supabase') {
          const sb = await getSupabaseBrowserClient()
          if (sb) {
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
        token: state.token,
        isAuthenticated: state.isAuthenticated,
        user: state.user,
        authMode: state.authMode,
      }),
      onRehydrateStorage: () => (state) => {
        state?.setHasHydrated(true)
      },
    }
  )
)
