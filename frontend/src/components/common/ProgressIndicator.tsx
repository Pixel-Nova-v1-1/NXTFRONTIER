'use client'

import { cn } from '@/lib/utils'
import type { OperationLifecycle, ProgressMode } from '@/services/progress/progressTypes'
import { LoadingSpinner } from './LoadingSpinner'

interface ProgressIndicatorProps {
  percent: number
  mode?: ProgressMode
  lifecycle?: OperationLifecycle
  variant?: 'bar' | 'ring'
  size?: 'sm' | 'md' | 'lg'
  label?: string
  className?: string
}

export function ProgressIndicator({
  percent,
  mode = 'determinate',
  lifecycle = 'processing',
  variant = 'bar',
  size = 'md',
  label,
  className,
}: ProgressIndicatorProps) {
  const safePercent = lifecycle === 'completed' ? 100 : Math.max(0, Math.min(99, Math.round(percent)))
  const isIndeterminate = mode === 'indeterminate' && lifecycle !== 'completed' && lifecycle !== 'failed'
  const isFailed = lifecycle === 'failed'
  const isCompleted = lifecycle === 'completed'
  const isCancelled = lifecycle === 'cancelled'

  if (variant === 'ring') {
    return (
      <LoadingSpinner
        className={cn(isFailed && 'text-destructive', isCancelled && 'opacity-60', className)}
        label={label || 'Operation progress'}
        progress={isIndeterminate ? undefined : safePercent}
        size={size}
      />
    )
  }

  const heightClass = size === 'sm' ? 'h-1.5' : size === 'lg' ? 'h-2.5' : 'h-2'
  const fillClass = isFailed
    ? 'bg-destructive'
    : isCompleted
      ? 'bg-emerald-500'
      : isCancelled
        ? 'bg-muted-foreground/60'
        : 'bg-primary'

  return (
    <div
      role="progressbar"
      aria-label={label || 'Operation progress'}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={isIndeterminate ? undefined : safePercent}
      className={cn(
        'relative w-full overflow-hidden rounded-full bg-secondary',
        heightClass,
        className,
      )}
    >
      {isIndeterminate ? (
        <div
          className={cn(
            'h-full w-2/5 rounded-full bg-primary/80 animate-pulse motion-reduce:animate-none',
          )}
        />
      ) : (
        <div
          className={cn(
            'h-full rounded-full transition-[width] duration-300 ease-out motion-reduce:transition-none',
            fillClass,
          )}
          style={{ width: `${safePercent}%` }}
        />
      )}
    </div>
  )
}
