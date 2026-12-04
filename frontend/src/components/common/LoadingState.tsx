'use client'

import { cn } from '@/lib/utils'
import { LoadingSpinner } from './LoadingSpinner'

interface LoadingStateProps {
  label?: string
  description?: string
  className?: string
  inline?: boolean
}

export function LoadingState({
  label = 'Loading...',
  description,
  className,
  inline = false,
}: LoadingStateProps) {
  if (inline) {
    return (
      <div
        role="status"
        aria-live="polite"
        className={cn('inline-flex items-center gap-2 text-xs text-muted-foreground', className)}
      >
        <LoadingSpinner size="sm" label={label} />
        <span>{label}</span>
      </div>
    )
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'flex flex-col items-center justify-center rounded-2xl border border-border/70 bg-card px-6 py-10 text-center gap-2 [--loader-surface:var(--card)]',
        className,
      )}
    >
      <LoadingSpinner size="md" label={label} />
      <p className="text-sm font-medium text-foreground">{label}</p>
      {description && <p className="text-xs text-muted-foreground max-w-md">{description}</p>}
    </div>
  )
}
