import { cn } from '@/lib/utils'
import { PixelLoading } from './PixelLoading'

interface LoadingSpinnerProps {
  className?: string
  size?: 'sm' | 'md' | 'lg'
  progress?: number
}

export function LoadingSpinner({ className, size = 'md', progress }: LoadingSpinnerProps) {
  return (
    <PixelLoading className={cn(className)} size={size} progress={progress} testId="loading-spinner" />
  )
}
