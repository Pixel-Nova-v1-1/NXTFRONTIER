import { cn } from '@/lib/utils'
import { Badge } from '@/components/ui/badge'

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string
  description?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between border-b border-border pb-5 mb-6">
      <div>
        <h1 className="text-2xl font-bold font-display tracking-tight text-foreground">
          {title}
        </h1>
        {description && (
          <p className="text-sm text-muted-foreground mt-1">{description}</p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </div>
  )
}

export function MasteryBadge({ level }: { level: string }) {
  const styles: Record<string, string> = {
    mastered: 'bg-emerald-tint text-emerald border-emerald/20',
    developing: 'bg-amber-tint text-amber border-amber/20',
    weak: 'bg-destructive-tint text-destructive border-destructive/20',
    not_started: 'bg-muted text-muted-foreground border-border',
  }
  const labels: Record<string, string> = {
    mastered: 'Mastered',
    developing: 'Developing',
    weak: 'Weak',
    not_started: 'Not Started',
  }
  return (
    <Badge
      variant="outline"
      className={cn('text-xs font-medium', styles[level] || styles.not_started)}
    >
      {labels[level] || level}
    </Badge>
  )
}
