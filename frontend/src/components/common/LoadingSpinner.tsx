// From Uiverse.io by Admin12121 - https://uiverse.io/Admin12121/black-sheep-17
// MIT License, Copyright (c) Admin12121 (Admin12121)
import { cn } from '@/lib/utils'
import './cube-loader.css'

interface LoadingSpinnerProps {
  className?: string
  size?: 'sm' | 'md' | 'lg'
  progress?: number
  label?: string
}

export function LoadingSpinner({ className, size = 'md', progress, label = 'Loading' }: LoadingSpinnerProps) {
  return (
    <span
      className={cn('cube-loader', `cube-loader--${size}`, className)}
      data-testid="loading-spinner"
      role={progress === undefined ? 'status' : 'progressbar'}
      aria-label={label}
      aria-valuenow={progress}
    >
      <span className="cube-loader__viewport" aria-hidden="true">
        <span className="cube-loader__scene">
          {Array.from({ length: 8 }, (_, index) => (
            <span key={index} className={`box box${index}`}><span /></span>
          ))}
          <span className="cube-loader-ground"><span /></span>
        </span>
      </span>
      {progress !== undefined && <span className="text-xs tabular-nums" aria-hidden="true">{progress}%</span>}
    </span>
  )
}
