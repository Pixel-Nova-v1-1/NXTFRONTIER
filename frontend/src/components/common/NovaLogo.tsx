import { cn } from '@/lib/utils'

export function NovaLogo({
  className,
  compact = false,
}: {
  className?: string
  compact?: boolean
}) {
  return (
    <div className={cn('flex items-center gap-2.5', className)}>
      <svg
        width="28"
        height="28"
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect width="32" height="32" rx="8" className="fill-primary" />
        <path
          d="M7.5 10.5C7.5 9.67 8.17 9 9 9H15V23H9C8.17 23 7.5 22.33 7.5 21.5V10.5Z"
          fill="white"
          fillOpacity="0.95"
        />
        <path
          d="M17 9H23C23.83 9 24.5 9.67 24.5 10.5V21.5C24.5 22.33 23.83 23 23 23H17V9Z"
          className="fill-teal"
        />
      </svg>
      {!compact && (
        <div className="flex flex-col leading-none">
          <span className="font-display text-[15px] font-bold tracking-tight text-foreground">
            Nova Study
          </span>
          <span className="text-[10px] font-medium text-muted-foreground mt-0.5">
            Learn Smarter. Adapt Faster.
          </span>
        </div>
      )}
    </div>
  )
}
