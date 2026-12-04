import Link from 'next/link'
import { cn } from '@/lib/utils'

export function NovaLogo({
  className,
  compact = false,
}: {
  className?: string
  compact?: boolean
}) {
  return (
    <Link href="/" className={cn('flex items-center gap-2.5 text-left', className)}>
      <img
        src="/nova-logo-mark.png"
        alt="Nova Study logo"
        width={34}
        height={34}
        className="h-[34px] w-[34px] shrink-0 object-contain"
      />
      {!compact && (
        <div className="flex flex-col items-start text-left leading-none">
          <span className="font-display text-[15px] font-bold tracking-tight text-foreground">
            Nova <span className="text-[#5b21b6] dark:text-[#a78bfa]">Study</span>
          </span>
          <span className="text-[10px] font-medium text-muted-foreground mt-0.5">
            Learn Smarter. Adapt Faster.
          </span>
        </div>
      )}
    </Link>
  )
}
