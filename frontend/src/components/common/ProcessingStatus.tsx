'use client'

import { AlertCircle, CheckCircle2, RotateCcw, Sparkles, X, Ban } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { ProgressIndicator } from './ProgressIndicator'
import type { ProgressState } from '@/services/progress/progressTypes'

interface ProcessingStatusProps {
  state: ProgressState
  title?: string
  compact?: boolean
  onCancel?: () => void
  onRetry?: () => void
  onDismiss?: () => void
  className?: string
}

export function ProcessingStatus({
  state,
  title,
  compact = false,
  onCancel,
  onRetry,
  onDismiss,
  className,
}: ProcessingStatusProps) {
  const isCompleted = state.lifecycle === 'completed'
  const isFailed = state.lifecycle === 'failed'
  const isCancelled = state.lifecycle === 'cancelled'
  const isActive = !isCompleted && !isFailed && !isCancelled
  const showPercent = state.mode !== 'indeterminate' || isCompleted
  const displayTitle = title || state.title || 'Processing...'

  const containerTone = isFailed
    ? 'border-destructive/40 bg-destructive/5'
    : isCompleted
      ? 'border-emerald-500/35 bg-emerald-500/5'
      : isCancelled
        ? 'border-border bg-muted/40'
        : 'border-primary/25 bg-primary/[0.04]'

  if (compact) {
    return (
      <div
        role="status"
        aria-live="polite"
        className={cn(
          'rounded-xl border px-3.5 py-2.5 space-y-2 transition-colors',
          containerTone,
          className,
        )}
      >
        <div className="flex items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 min-w-0">
            {isFailed ? (
              <AlertCircle className="h-3.5 w-3.5 text-destructive shrink-0" />
            ) : isCompleted ? (
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
            ) : isCancelled ? (
              <Ban className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 text-primary shrink-0 animate-pulse motion-reduce:animate-none" />
            )}
            <span className="font-medium text-foreground truncate">{state.stageLabel}</span>
            {state.mode === 'stage_estimated' && isActive && (
              <span className="text-[10px] text-muted-foreground shrink-0">(estimated)</span>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {showPercent && (
              <span className="font-semibold tabular-nums text-foreground">
                {state.percent}%
              </span>
            )}
            {isActive && state.canCancel !== false && onCancel && (
              <button
                type="button"
                onClick={onCancel}
                className="text-muted-foreground hover:text-foreground transition-colors"
                aria-label="Cancel operation"
                title="Cancel"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
            {(isFailed || isCancelled) && onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="text-primary hover:underline font-medium inline-flex items-center gap-1"
              >
                <RotateCcw className="h-3 w-3" /> Retry
              </button>
            )}
          </div>
        </div>
        <ProgressIndicator
          percent={state.percent}
          mode={state.mode}
          lifecycle={state.lifecycle}
          size="sm"
          label={state.stageLabel}
        />
        {isFailed && state.error && (
          <p className="text-xs text-destructive leading-snug">{state.error}</p>
        )}
        {!isFailed && state.description && (
          <p className="text-[11px] text-muted-foreground leading-snug truncate">
            {state.description}
          </p>
        )}
      </div>
    )
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'rounded-2xl border p-4 space-y-3 transition-colors',
        containerTone,
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex items-center gap-2">
            {isFailed ? (
              <AlertCircle className="h-4 w-4 text-destructive shrink-0" />
            ) : isCompleted ? (
              <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
            ) : isCancelled ? (
              <Ban className="h-4 w-4 text-muted-foreground shrink-0" />
            ) : (
              <Sparkles className="h-4 w-4 text-primary shrink-0 animate-pulse motion-reduce:animate-none" />
            )}
            <h4 className="text-sm font-semibold text-foreground truncate">{displayTitle}</h4>
          </div>
          <p className="text-sm font-medium text-foreground/90">
            {state.stageLabel}
            {state.mode === 'stage_estimated' && isActive && (
              <span className="ml-1.5 text-xs font-normal text-muted-foreground">
                (estimated stage progress)
              </span>
            )}
          </p>
          {isFailed && state.error ? (
            <p className="text-xs text-destructive leading-relaxed">{state.error}</p>
          ) : state.description ? (
            <p className="text-xs text-muted-foreground leading-relaxed">{state.description}</p>
          ) : null}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {showPercent && (
            <span className="text-xl font-bold tabular-nums tracking-tight text-foreground">
              {state.percent}%
            </span>
          )}
          {onDismiss && !isActive && (
            <Button
              type="button"
              size="icon"
              variant="ghost"
              className="h-7 w-7"
              onClick={onDismiss}
              aria-label="Dismiss status"
            >
              <X className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </div>

      <ProgressIndicator
        percent={state.percent}
        mode={state.mode}
        lifecycle={state.lifecycle}
        size="md"
        label={`${displayTitle}: ${state.stageLabel}`}
      />

      {(isActive && state.canCancel !== false && onCancel) || ((isFailed || isCancelled) && onRetry) ? (
        <div className="flex items-center justify-end gap-2 pt-0.5">
          {isActive && state.canCancel !== false && onCancel && (
            <Button type="button" size="sm" variant="ghost" onClick={onCancel} className="h-7 text-xs">
              Cancel
            </Button>
          )}
          {(isFailed || isCancelled) && onRetry && (
            <Button type="button" size="sm" variant="outline" onClick={onRetry} className="h-7 text-xs">
              <RotateCcw className="mr-1.5 h-3 w-3" />
              Try again
            </Button>
          )}
        </div>
      ) : null}
    </div>
  )
}
