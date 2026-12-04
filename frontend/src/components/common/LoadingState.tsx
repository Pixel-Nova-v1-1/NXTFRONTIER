'use client'

import { Loader2 } from 'lucide-react'
import { cn } from '@/lib/utils'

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
        <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none text-primary" />
        <span>{label}</span>
      </div>
    )
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'flex flex-col items-center justify-center rounded-2xl border border-border/70 bg-card/60 px-6 py-10 text-center gap-2',
        className,
      )}
    >
      <Loader2 className="h-6 w-6 animate-spin motion-reduce:animate-none text-primary" />
      <p className="text-sm font-medium text-foreground">{label}</p>
      {description && <p className="text-xs text-muted-foreground max-w-md">{description}</p>}
    </div>
  )
}
