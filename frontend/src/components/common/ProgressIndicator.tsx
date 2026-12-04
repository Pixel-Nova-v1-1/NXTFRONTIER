'use client'

import { cn } from '@/lib/utils'
import type { OperationLifecycle, ProgressMode } from '@/services/progress/progressTypes'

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
    const dim = size === 'sm' ? 28 : size === 'lg' ? 52 : 38
    const stroke = size === 'sm' ? 3 : 3.5
    const radius = (dim - stroke) / 2
    const circumference = 2 * Math.PI * radius
    const dashOffset = isIndeterminate
      ? circumference * 0.65
      : circumference - (safePercent / 100) * circumference

    const strokeColor = isFailed
      ? 'stroke-destructive'
      : isCompleted
        ? 'stroke-emerald-500'
        : isCancelled
          ? 'stroke-muted-foreground'
          : 'stroke-primary'

    return (
      <div
        role="progressbar"
        aria-label={label || 'Operation progress'}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={isIndeterminate ? undefined : safePercent}
        className={cn('relative inline-flex items-center justify-center shrink-0', className)}
        style={{ width: dim, height: dim }}
      >
        <svg
          width={dim}
          height={dim}
          viewBox={`0 0 ${dim} ${dim}`}
          className={cn(
            '-rotate-90',
            isIndeterminate && 'animate-spin motion-reduce:animate-none',
          )}
        >
          <circle
            cx={dim / 2}
            cy={dim / 2}
            r={radius}
            fill="none"
            strokeWidth={stroke}
            className="stroke-muted"
          />
          <circle
            cx={dim / 2}
            cy={dim / 2}
            r={radius}
            fill="none"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            className={cn(strokeColor, 'transition-[stroke-dashoffset] duration-300 ease-out')}
          />
        </svg>
        {!isIndeterminate && size !== 'sm' && (
          <span className="absolute text-[10px] font-semibold tabular-nums text-foreground">
            {safePercent}%
          </span>
        )}
      </div>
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
