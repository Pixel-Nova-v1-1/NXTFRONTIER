'use client'

import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'

export const SETTLE_DELAY_MS = 300

const SECURE_KEYS = [
  'secure',
  'securityLevel',
  'startOnLoad',
  'maxTextSize',
  'suppressErrorRendering',
  'maxEdges',
  'htmlLabels',
  'themeCSS',
  'theme',
]

function withNaturalWidth(svg: string): string {
  const rootTag = /<svg\b[^>]*>/.exec(svg)?.[0]
  const viewBoxWidth =
    rootTag && /viewBox="[-\d.]+ [-\d.]+ ([\d.]+) [\d.]+"/.exec(rootTag)?.[1]
  if (!rootTag || !viewBoxWidth) return svg
  const pinnedTag = rootTag
    .replace(' width="100%"', ` width="${viewBoxWidth}"`)
    .replace(/max-width:\s*[\d.]+px;?/, '')
  return svg.replace(rootTag, pinnedTag)
}

type RenderState = { status: 'pending' } | { status: 'ready'; svg: string } | { status: 'failed' }

interface MermaidBlockProps {
  source: string
  isDark: boolean
  codeBlock: ReactNode
}

export function MermaidBlock({ source, isDark, codeBlock }: MermaidBlockProps) {
  const [state, setState] = useState<RenderState>({ status: 'pending' })
  const [showCode, setShowCode] = useState(false)
  const diagramId = `mermaid-${useId().replace(/:/g, '')}`
  const attempts = useRef(0)

  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(async () => {
      const renderId = `${diagramId}-${++attempts.current}`
      try {
        const { default: mermaid } = await import('mermaid')
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'strict',
          htmlLabels: false,
          suppressErrorRendering: true,
          secure: SECURE_KEYS,
          theme: isDark ? 'dark' : 'default',
        })
        if (!(await mermaid.parse(source, { suppressErrors: true }))) {
          if (!cancelled) setState({ status: 'failed' })
          return
        }
        const { svg } = await mermaid.render(renderId, source)
        if (!cancelled) setState({ status: 'ready', svg: withNaturalWidth(svg) })
      } catch {
        document.getElementById(`d${renderId}`)?.remove()
        if (!cancelled) setState({ status: 'failed' })
      }
    }, SETTLE_DELAY_MS)

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [source, isDark, diagramId])

  if (state.status !== 'ready') {
    return <>{codeBlock}</>
  }

  return (
    <div className="my-4">
      <div className="mb-1 flex justify-end">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-muted-foreground"
          onClick={() => setShowCode((value) => !value)}
        >
          {showCode ? 'Show diagram' : 'Show code'}
        </Button>
      </div>
      {showCode ? (
        codeBlock
      ) : (
        <div
          className="overflow-x-auto rounded-md border border-border p-4 [&_svg]:mx-auto [&_svg]:h-auto"
          data-testid="mermaid-diagram"
          dangerouslySetInnerHTML={{ __html: state.svg }}
        />
      )}
    </div>
  )
}
