'use client'

import { useState } from 'react'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible'
import { Database, Server, ChevronDown } from 'lucide-react'
import { ConnectionError } from '@/lib/types/config'

interface ConnectionErrorOverlayProps {
  error: ConnectionError
  onRetry: () => void
}

export function ConnectionErrorOverlay({
  error,
  onRetry,
}: ConnectionErrorOverlayProps) {
  const [showDetails, setShowDetails] = useState(false)
  const isApiError = error.type === 'api-unreachable'

  return (
    <div
      className="fixed inset-0 bg-background z-50 flex items-center justify-center p-4"
      role="alert"
      aria-live="assertive"
      aria-atomic="true"
    >
      <Card className="max-w-xl w-full p-6 space-y-5">
        <div className="flex items-center gap-4">
          {isApiError ? (
            <Server className="w-10 h-10 text-destructive shrink-0" aria-hidden="true" />
          ) : (
            <Database className="w-10 h-10 text-destructive shrink-0" aria-hidden="true" />
          )}
          <div>
            <h1 className="text-xl font-bold font-display">
              {isApiError ? 'Cannot reach Nova Study API' : 'Database unavailable'}
            </h1>
            <p className="text-sm text-muted-foreground">
              {isApiError
                ? 'Ensure the FastAPI backend is running on port 5055 (or configured API_URL).'
                : 'SQLite storage did not respond to the startup health check.'}
            </p>
          </div>
        </div>

        <div className="text-sm bg-muted p-4 rounded-md space-y-1.5">
          <p className="font-medium">Start backend locally:</p>
          <code className="block text-xs font-mono text-foreground">
            python run_api.py
          </code>
        </div>

        {error.details && (
          <Collapsible open={showDetails} onOpenChange={setShowDetails}>
            <CollapsibleTrigger asChild>
              <Button variant="ghost" size="sm" className="w-full justify-between">
                <span>Technical details</span>
                <ChevronDown
                  className={`w-4 h-4 transition-transform ${showDetails ? 'rotate-180' : ''}`}
                />
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent className="pt-2">
              <div className="space-y-1.5 text-xs bg-muted p-3 rounded font-mono">
                {error.details.attemptedUrl && (
                  <div>URL: {error.details.attemptedUrl}</div>
                )}
                {error.details.technicalMessage && (
                  <div>Error: {error.details.technicalMessage}</div>
                )}
              </div>
            </CollapsibleContent>
          </Collapsible>
        )}

        <Button onClick={onRetry} className="w-full">
          Retry Connection
        </Button>
      </Card>
    </div>
  )
}
