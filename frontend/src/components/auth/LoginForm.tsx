'use client'

import { useState, useEffect } from 'react'
import type { ComponentProps } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/lib/hooks/use-auth'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { AlertCircle, CheckCircle2, Eye, EyeOff } from 'lucide-react'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'
import { NovaLogo } from '@/components/common/NovaLogo'

function PasswordInput(props: Omit<ComponentProps<typeof Input>, 'type' | 'className'>) {
  const [visible, setVisible] = useState(false)

  return (
    <div className="relative">
      <Input
        {...props}
        type={visible ? 'text' : 'password'}
        className="pr-10 [&::-ms-reveal]:hidden"
      />
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="absolute right-1 top-1/2 size-7 -translate-y-1/2 text-muted-foreground"
        aria-label={visible ? 'Hide password' : 'Show password'}
        aria-controls={props.id}
        onClick={() => setVisible((current) => !current)}
      >
        {visible ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
      </Button>
    </div>
  )
}

export function LoginForm() {
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [notice, setNotice] = useState<string | null>(null)

  const {
    login, loginWithEmail, signupWithEmail, isLoading, error,
    authMode, authInitialized, isAuthenticated,
  } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (authInitialized && isAuthenticated) {
      const redirectPath = sessionStorage.getItem('redirectAfterLogin')
      sessionStorage.removeItem('redirectAfterLogin')
      router.replace(redirectPath || '/dashboard')
    }
  }, [authInitialized, isAuthenticated, router])

  if (!authInitialized || isAuthenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <LoadingSpinner />
      </div>
    )
  }

  const handlePasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (password.trim()) {
      await login(password)
    }
  }

  const handleSupabaseSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setNotice(null)
    if (!email.trim() || !password) return

    if (mode === 'login') {
      await loginWithEmail(email.trim(), password)
    } else {
      const res = await signupWithEmail(email.trim(), password, displayName.trim())
      if (res.ok && res.confirmationRequired) {
        setNotice('Account created! Please check your email to confirm your address, then sign in.')
        setMode('login')
      }
    }
  }

  const isSupabase = authMode === 'supabase'

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-3 items-center text-center">
          <NovaLogo />
          <CardTitle className="text-xl font-display">
            {isSupabase
              ? mode === 'login'
                ? 'Sign in to Nova Study'
                : 'Create your Nova Study account'
              : 'Sign in to Nova Study'}
          </CardTitle>
          <CardDescription>
            {isSupabase
              ? 'Access your private study documents, progress, and AI tutor from any device.'
              : 'Enter your workspace access password to continue learning.'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {isSupabase ? (
            <div className="space-y-4">
              <div className="grid grid-cols-2 rounded-lg bg-muted p-1">
                <button
                  type="button"
                  onClick={() => {
                    setMode('login')
                    setNotice(null)
                  }}
                  className={`rounded-md py-1.5 text-xs font-medium transition-colors ${
                    mode === 'login' ? 'bg-background shadow-xs text-foreground' : 'text-muted-foreground'
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode('signup')
                    setNotice(null)
                  }}
                  className={`rounded-md py-1.5 text-xs font-medium transition-colors ${
                    mode === 'signup' ? 'bg-background shadow-xs text-foreground' : 'text-muted-foreground'
                  }`}
                >
                  Create Account
                </button>
              </div>

              <form onSubmit={handleSupabaseSubmit} className="space-y-3.5">
                {mode === 'signup' && (
                  <div className="space-y-1">
                    <Label htmlFor="displayName" className="text-xs">
                      Display Name
                    </Label>
                    <Input
                      id="displayName"
                      type="text"
                      placeholder="Your name"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      disabled={isLoading}
                    />
                  </div>
                )}
                <div className="space-y-1">
                  <Label htmlFor="email" className="text-xs">
                    Email
                  </Label>
                  <Input
                    id="email"
                    type="email"
                    placeholder="student@example.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    disabled={isLoading}
                    required
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="password" className="text-xs">
                    Password
                  </Label>
                  <PasswordInput
                    key={mode}
                    id="password"
                    autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                    placeholder={mode === 'signup' ? 'At least 6 characters' : 'Your password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    disabled={isLoading}
                    required
                  />
                </div>

                {notice && (
                  <div className="flex items-start gap-2 text-emerald text-xs bg-emerald/10 rounded-md p-2.5">
                    <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>{notice}</span>
                  </div>
                )}

                {error && (
                  <div className="flex items-start gap-2 text-destructive text-xs bg-destructive/10 rounded-md p-2.5">
                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>{error}</span>
                  </div>
                )}

                <Button
                  type="submit"
                  className="w-full"
                  disabled={isLoading || !email.trim() || !password}
                >
                  {isLoading
                    ? mode === 'login'
                      ? 'Signing in...'
                      : 'Creating account...'
                    : mode === 'login'
                      ? 'Sign In'
                      : 'Create Account'}
                </Button>
              </form>
            </div>
          ) : (
            <form onSubmit={handlePasswordSubmit} className="space-y-4">
              <PasswordInput
                id="access-password"
                aria-label="Access password"
                autoComplete="current-password"
                placeholder="Access password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={isLoading}
              />
              {error && (
                <div className="flex items-center gap-2 text-destructive text-sm">
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span>{error}</span>
                </div>
              )}
              <Button type="submit" className="w-full" disabled={isLoading || !password.trim()}>
                {isLoading ? 'Signing in...' : 'Sign In'}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
