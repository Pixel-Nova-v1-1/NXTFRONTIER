'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Link from 'next/link'
import {
  BookOpen,
  BotMessageSquare,
  ChevronRight,
  Download,
  Maximize2,
  Minimize2,
  RotateCcw,
  Search,
  Sparkles,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import type { MindMapNode } from '@/lib/types/novastudy'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'

interface PositionedNode {
  node: MindMapNode
  x: number
  y: number
  width: number
  height: number
  parentId: string | null
  ancestors: string[]
}

interface EdgeCurve {
  id: string
  fromX: number
  fromY: number
  toX: number
  toY: number
  colorKey: string
  isHighlighted: boolean
}

const NODE_WIDTH_BY_DEPTH = [230, 210, 200, 195, 190]
const NODE_HEIGHT = 54
const LEVEL_GAP_X = 78
const SIBLING_GAP_Y = 20

const BRANCH_THEME: Record<
  string,
  {
    bg: string
    border: string
    selectedBorder: string
    stroke: string
    badge: string
    dot: string
  }
> = {
  emerald: {
    bg: 'bg-emerald-50/90 dark:bg-emerald-950/45',
    border: 'border-emerald-300/80 dark:border-emerald-700/70',
    selectedBorder: 'ring-2 ring-emerald-500 border-emerald-500',
    stroke: '#10b981',
    badge: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-200',
    dot: 'bg-emerald-500',
  },
  indigo: {
    bg: 'bg-indigo-50/90 dark:bg-indigo-950/45',
    border: 'border-indigo-300/80 dark:border-indigo-700/70',
    selectedBorder: 'ring-2 ring-indigo-500 border-indigo-500',
    stroke: '#6366f1',
    badge: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-900/60 dark:text-indigo-200',
    dot: 'bg-indigo-500',
  },
  amber: {
    bg: 'bg-amber-50/90 dark:bg-amber-950/45',
    border: 'border-amber-300/80 dark:border-amber-700/70',
    selectedBorder: 'ring-2 ring-amber-500 border-amber-500',
    stroke: '#f59e0b',
    badge: 'bg-amber-100 text-amber-800 dark:bg-amber-900/60 dark:text-amber-200',
    dot: 'bg-amber-500',
  },
  rose: {
    bg: 'bg-rose-50/90 dark:bg-rose-950/45',
    border: 'border-rose-300/80 dark:border-rose-700/70',
    selectedBorder: 'ring-2 ring-rose-500 border-rose-500',
    stroke: '#f43f5e',
    badge: 'bg-rose-100 text-rose-800 dark:bg-rose-900/60 dark:text-rose-200',
    dot: 'bg-rose-500',
  },
  teal: {
    bg: 'bg-teal-50/90 dark:bg-teal-950/45',
    border: 'border-teal-300/80 dark:border-teal-700/70',
    selectedBorder: 'ring-2 ring-teal-500 border-teal-500',
    stroke: '#14b8a6',
    badge: 'bg-teal-100 text-teal-800 dark:bg-teal-900/60 dark:text-teal-200',
    dot: 'bg-teal-500',
  },
  violet: {
    bg: 'bg-violet-50/90 dark:bg-violet-950/45',
    border: 'border-violet-300/80 dark:border-violet-700/70',
    selectedBorder: 'ring-2 ring-violet-500 border-violet-500',
    stroke: '#8b5cf6',
    badge: 'bg-violet-100 text-violet-800 dark:bg-violet-900/60 dark:text-violet-200',
    dot: 'bg-violet-500',
  },
}

function getTheme(colorKey: string) {
  return BRANCH_THEME[colorKey] || BRANCH_THEME.emerald
}

function collectAllExpandableIds(node: MindMapNode): string[] {
  const ids: string[] = []
  if (node.children?.length) {
    ids.push(node.id)
    for (const ch of node.children) {
      ids.push(...collectAllExpandableIds(ch))
    }
  }
  return ids
}

function computeTreeLayout(
  root: MindMapNode,
  expandedIds: Set<string>,
  selectedId: string | null
): {
  nodes: PositionedNode[]
  edges: EdgeCurve[]
  totalWidth: number
  totalHeight: number
} {
  const spanMap = new Map<string, number>()

  function measureSpan(node: MindMapNode): number {
    const isExpanded = expandedIds.has(node.id) && node.children && node.children.length > 0
    if (!isExpanded) {
      spanMap.set(node.id, NODE_HEIGHT)
      return NODE_HEIGHT
    }
    let sum = 0
    node.children.forEach((child, i) => {
      sum += measureSpan(child)
      if (i > 0) sum += SIBLING_GAP_Y
    })
    const span = Math.max(NODE_HEIGHT, sum)
    spanMap.set(node.id, span)
    return span
  }

  const totalHeight = Math.max(240, measureSpan(root) + 80)
  const positioned: PositionedNode[] = []
  const edges: EdgeCurve[] = []
  let maxX = 400

  function place(
    node: MindMapNode,
    depth: number,
    x: number,
    topY: number,
    parentId: string | null,
    parentPos: PositionedNode | null,
    ancestors: string[]
  ) {
    const w = NODE_WIDTH_BY_DEPTH[Math.min(depth, NODE_WIDTH_BY_DEPTH.length - 1)]
    const span = spanMap.get(node.id) || NODE_HEIGHT
    const centerY = topY + span / 2
    const y = centerY - NODE_HEIGHT / 2

    const item: PositionedNode = {
      node,
      x,
      y,
      width: w,
      height: NODE_HEIGHT,
      parentId,
      ancestors,
    }
    positioned.push(item)
    maxX = Math.max(maxX, x + w + 80)

    if (parentPos) {
      edges.push({
        id: `${parentPos.node.id}->${node.id}`,
        fromX: parentPos.x + parentPos.width,
        fromY: parentPos.y + parentPos.height / 2,
        toX: x,
        toY: y + NODE_HEIGHT / 2,
        colorKey: node.color_key,
        isHighlighted: selectedId === node.id || selectedId === parentPos.node.id,
      })
    }

    const isExpanded = expandedIds.has(node.id) && node.children && node.children.length > 0
    if (isExpanded) {
      let curY = topY
      for (const child of node.children) {
        const childSpan = spanMap.get(child.id) || NODE_HEIGHT
        place(
          child,
          depth + 1,
          x + w + LEVEL_GAP_X,
          curY,
          node.id,
          item,
          [...ancestors, node.label]
        )
        curY += childSpan + SIBLING_GAP_Y
      }
    }
  }

  place(root, 0, 48, 40, null, null, [])

  return {
    nodes: positioned,
    edges,
    totalWidth: maxX,
    totalHeight,
  }
}

function treeToMarkdown(node: MindMapNode, indent = 0): string {
  const prefix = indent === 0 ? '# ' : `${'  '.repeat(indent - 1)}- `
  const cit = node.citations?.length ? ` _(${node.citations.join(', ')})_` : ''
  const lines = [`${prefix}**${node.label}**${node.summary ? `: ${node.summary}` : ''}${cit}`]
  for (const ch of node.children || []) {
    lines.push(treeToMarkdown(ch, indent + 1))
  }
  return lines.join('\n')
}

export function InteractiveMindMap({
  rootNode,
  subjectId,
  materialId,
  onExpandNode,
  expandingNodeId,
}: {
  rootNode: MindMapNode
  subjectId: string
  materialId?: string | null
  onExpandNode?: (nodeId: string) => void
  expandingNodeId?: string | null
}) {
  const containerRef = useRef<HTMLDivElement | null>(null)

  // NotebookLM default: root + depth-1 branches expanded so depth 0..2 are visible initially
  const defaultExpanded = useMemo(() => {
    const set = new Set<string>([rootNode.id])
    for (const ch of rootNode.children || []) {
      set.add(ch.id)
    }
    return set
  }, [rootNode])

  const [expandedIds, setExpandedIds] = useState<Set<string>>(defaultExpanded)
  const [selectedId, setSelectedId] = useState<string>(rootNode.id)
  const [searchQuery, setSearchQuery] = useState('')
  const [zoom, setZoom] = useState(0.92)
  const [pan, setPan] = useState({ x: 20, y: 20 })
  const [dragging, setDragging] = useState<{ startX: number; startY: number; origX: number; origY: number } | null>(null)

  useEffect(() => {
    setExpandedIds(defaultExpanded)
    setSelectedId(rootNode.id)
    setPan({ x: 20, y: 20 })
  }, [rootNode.id, defaultExpanded])

  const layout = useMemo(
    () => computeTreeLayout(rootNode, expandedIds, selectedId),
    [rootNode, expandedIds, selectedId]
  )

  const selectedPositioned = useMemo(
    () => layout.nodes.find((n) => n.node.id === selectedId) || layout.nodes[0],
    [layout.nodes, selectedId]
  )

  const toggleNode = useCallback((nodeId: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev)
      if (next.has(nodeId)) {
        next.delete(nodeId)
      } else {
        next.add(nodeId)
      }
      return next
    })
  }, [])

  const expandAll = () => {
    setExpandedIds(new Set(collectAllExpandableIds(rootNode)))
  }

  const collapseToTopics = () => {
    setExpandedIds(new Set([rootNode.id]))
  }

  const fitView = useCallback(() => {
    const el = containerRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const scaleX = (rect.width - 40) / Math.max(1, layout.totalWidth)
    const scaleY = (rect.height - 40) / Math.max(1, layout.totalHeight)
    const nextZoom = Math.max(0.45, Math.min(1.15, Math.min(scaleX, scaleY)))
    setZoom(Number(nextZoom.toFixed(2)))
    setPan({
      x: 16,
      y: Math.max(16, (rect.height - layout.totalHeight * nextZoom) / 2),
    })
  }, [layout.totalHeight, layout.totalWidth])

  useEffect(() => {
    fitView()
  }, [rootNode.id, fitView])

  const exportMarkdown = () => {
    const md = treeToMarkdown(rootNode)
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${rootNode.label.toLowerCase().replace(/[^a-z0-9]+/g, '-') || 'mind-map'}.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  const normalizedSearch = searchQuery.trim().toLowerCase()

  const tutorQueryHref = useMemo(() => {
    const node = selectedPositioned?.node
    if (!node) return '/tutor'
    const prompt = encodeURIComponent(
      `Explain "${node.label}" in detail using my study materials${node.summary ? ` (context: ${node.summary})` : ''}.`
    )
    const qs = new URLSearchParams({ subjectId, prompt: decodeURIComponent(prompt) })
    if (materialId) qs.set('materialId', materialId)
    return `/tutor?${qs.toString()}`
  }, [selectedPositioned, subjectId, materialId])

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
      {/* Main Interactive Mind Map Canvas */}
      <div className="xl:col-span-8 flex flex-col rounded-xl border border-border bg-card overflow-hidden shadow-xs">
        {/* Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/35 px-3 py-2">
          <div className="flex items-center gap-1.5 flex-wrap">
            <Button variant="outline" size="sm" className="h-8 text-xs gap-1" onClick={expandAll}>
              <Maximize2 className="h-3.5 w-3.5" />
              Expand All
            </Button>
            <Button variant="outline" size="sm" className="h-8 text-xs gap-1" onClick={collapseToTopics}>
              <Minimize2 className="h-3.5 w-3.5" />
              Collapse
            </Button>
            <Button variant="outline" size="sm" className="h-8 text-xs gap-1" onClick={fitView}>
              <RotateCcw className="h-3.5 w-3.5" />
              Fit
            </Button>
            <div className="flex items-center border border-border rounded-md bg-background">
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setZoom((z) => Math.max(0.35, Number((z - 0.12).toFixed(2))))}
                aria-label="Zoom out"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </Button>
              <span className="px-2 text-xs font-mono text-muted-foreground">
                {Math.round(zoom * 100)}%
              </span>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setZoom((z) => Math.min(1.8, Number((z + 0.12).toFixed(2))))}
                aria-label="Zoom in"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="relative w-44">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2" />
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter nodes..."
                className="h-8 pl-8 text-xs"
              />
            </div>
            <Button variant="outline" size="sm" className="h-8 text-xs gap-1" onClick={exportMarkdown}>
              <Download className="h-3.5 w-3.5" />
              Export .md
            </Button>
          </div>
        </div>

        {/* Pan & Zoom Canvas */}
        <div
          ref={containerRef}
          className={cn(
            'relative h-[560px] w-full overflow-hidden select-none',
            'bg-[radial-gradient(#cbd5e1_1px,transparent_1px)] dark:bg-[radial-gradient(#334155_1px,transparent_1px)] [background-size:20px_20px]',
            dragging ? 'cursor-grabbing' : 'cursor-grab'
          )}
          onMouseDown={(e) => {
            if ((e.target as HTMLElement).closest('[data-mindmap-node="true"]')) return
            setDragging({
              startX: e.clientX,
              startY: e.clientY,
              origX: pan.x,
              origY: pan.y,
            })
          }}
          onMouseMove={(e) => {
            if (!dragging) return
            setPan({
              x: dragging.origX + (e.clientX - dragging.startX),
              y: dragging.origY + (e.clientY - dragging.startY),
            })
          }}
          onMouseUp={() => setDragging(null)}
          onMouseLeave={() => setDragging(null)}
          onWheel={(e) => {
            if (e.ctrlKey || e.metaKey) {
              e.preventDefault()
              const delta = e.deltaY < 0 ? 0.08 : -0.08
              setZoom((z) => Math.max(0.35, Math.min(1.8, Number((z + delta).toFixed(2)))))
            } else if (Math.abs(e.deltaX) > 0) {
              // Two-finger trackpad pan only; ignore pure vertical mouse-wheel scrolling
              setPan((p) => ({ x: p.x - e.deltaX * 0.5, y: p.y - e.deltaY * 0.5 }))
            }
          }}
        >
          <div
            className={cn(
              'origin-top-left',
              !dragging && 'transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]'
            )}
            style={{
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              width: layout.totalWidth,
              height: layout.totalHeight,
            }}
          >
            {/* Curved Bezier Connectors */}
            <svg
              width={layout.totalWidth}
              height={layout.totalHeight}
              className="absolute inset-0 pointer-events-none"
            >
              {layout.edges.map((edge) => {
                const dx = (edge.toX - edge.fromX) * 0.52
                const d = `M ${edge.fromX} ${edge.fromY} C ${edge.fromX + dx} ${edge.fromY}, ${edge.toX - dx} ${edge.toY}, ${edge.toX} ${edge.toY}`
                const stroke = getTheme(edge.colorKey).stroke
                return (
                  <path
                    key={edge.id}
                    d={d}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={edge.isHighlighted ? 2.8 : 1.9}
                    strokeOpacity={edge.isHighlighted ? 0.95 : 0.55}
                    className="transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]"
                  />
                )
              })}
            </svg>

            {/* Interactive Nodes */}
            {layout.nodes.map(({ node, x, y, width, height }) => {
              const theme = getTheme(node.color_key)
              const hasChildren = (node.children?.length || 0) > 0
              const isExpanded = expandedIds.has(node.id)
              const isSelected = selectedId === node.id
              const matchesSearch =
                !normalizedSearch ||
                node.label.toLowerCase().includes(normalizedSearch) ||
                node.summary.toLowerCase().includes(normalizedSearch)

              return (
                <div
                  key={node.id}
                  data-mindmap-node="true"
                  onClick={() => setSelectedId(node.id)}
                  style={{
                    left: x,
                    top: y,
                    width,
                    height,
                    transition:
                      'left 360ms cubic-bezier(0.22, 1, 0.36, 1), top 360ms cubic-bezier(0.22, 1, 0.36, 1), transform 220ms cubic-bezier(0.22, 1, 0.36, 1), opacity 260ms ease, box-shadow 220ms ease',
                  }}
                  className={cn(
                    'absolute rounded-xl border px-3 py-2 flex items-center justify-between gap-2 shadow-xs cursor-pointer hover:-translate-y-0.5 hover:shadow-md animate-in fade-in zoom-in-95 duration-300',
                    node.depth === 0
                      ? 'bg-primary text-primary-foreground border-primary shadow-md'
                      : cn(theme.bg, theme.border, 'text-foreground'),
                    isSelected && (node.depth === 0 ? 'ring-2 ring-primary/50 ring-offset-2' : theme.selectedBorder),
                    !matchesSearch && 'opacity-30'
                  )}
                >
                  <div className="min-w-0 flex items-center gap-2">
                    {node.depth > 0 && <span className={cn('h-2 w-2 rounded-full shrink-0', theme.dot)} />}
                    <div className="min-w-0">
                      <p className="text-xs font-semibold leading-tight line-clamp-2">{node.label}</p>
                      {node.citations?.length > 0 && node.depth > 0 && (
                        <p className="text-[10px] text-muted-foreground truncate mt-0.5">
                          {node.citations[0]}
                        </p>
                      )}
                    </div>
                  </div>

                  {hasChildren && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        toggleNode(node.id)
                      }}
                      title={isExpanded ? 'Collapse branch' : `Expand ${node.children.length} subtopics`}
                      className={cn(
                        'shrink-0 h-6 min-w-6 px-1.5 rounded-full text-[11px] font-mono font-semibold flex items-center justify-center transition-colors',
                        node.depth === 0
                          ? 'bg-primary-foreground/20 text-primary-foreground hover:bg-primary-foreground/30'
                          : cn(theme.badge, 'hover:opacity-85')
                      )}
                    >
                      {isExpanded ? '−' : `+${node.children.length}`}
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* NotebookLM-style Node Inspector & Deep-Dive Sidebar */}
      <div className="xl:col-span-4 rounded-xl border border-border bg-card p-5 flex flex-col justify-between gap-4 shadow-xs">
        {selectedPositioned ? (
          <div className="space-y-4">
            {/* Breadcrumb */}
            <div className="flex flex-wrap items-center gap-1 text-[11px] text-muted-foreground">
              {selectedPositioned.ancestors.map((anc, i) => (
                <span key={`${anc}-${i}`} className="inline-flex items-center gap-1">
                  <span className="truncate max-w-[110px]">{anc}</span>
                  <ChevronRight className="h-3 w-3 shrink-0" />
                </span>
              ))}
              <span className="font-medium text-foreground truncate">{selectedPositioned.node.label}</span>
            </div>

            <div className="space-y-2">
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-lg font-display font-bold leading-snug">
                  {selectedPositioned.node.label}
                </h3>
                {selectedPositioned.node.mastery_level && (
                  <Badge variant="outline" className="text-[10px] capitalize shrink-0">
                    {selectedPositioned.node.mastery_level.replace('_', ' ')}
                  </Badge>
                )}
              </div>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {selectedPositioned.node.summary ||
                  'Click "Expand Deeper with AI" or ask the AI Tutor to explore this concept from your materials.'}
              </p>
            </div>

            {/* Source Citations */}
            <div className="space-y-1.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                <BookOpen className="h-3.5 w-3.5" />
                Source Citations
              </p>
              {selectedPositioned.node.citations?.length ? (
                <div className="flex flex-wrap gap-1.5">
                  {selectedPositioned.node.citations.map((cit, idx) => (
                    <Badge key={idx} variant="secondary" className="text-xs font-normal">
                      {cit}
                    </Badge>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">
                  Synthesized across your subject overview.
                </p>
              )}
            </div>

            {/* Direct Child Subtopics Quick Preview */}
            {selectedPositioned.node.children?.length > 0 && (
              <div className="space-y-2 pt-2 border-t border-border">
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Sub-branches ({selectedPositioned.node.children.length})
                </p>
                <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                  {selectedPositioned.node.children.map((child) => (
                    <button
                      key={child.id}
                      type="button"
                      onClick={() => {
                        setExpandedIds((prev) => new Set(prev).add(selectedPositioned.node.id))
                        setSelectedId(child.id)
                      }}
                      className="w-full text-left rounded-lg border border-border px-3 py-2 hover:bg-muted/50 transition-colors"
                    >
                      <p className="text-xs font-medium">{child.label}</p>
                      {child.summary && (
                        <p className="text-[11px] text-muted-foreground line-clamp-1 mt-0.5">
                          {child.summary}
                        </p>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : null}

        {/* NotebookLM-style Actions */}
        {selectedPositioned && (
          <div className="space-y-2 pt-3 border-t border-border">
            {onExpandNode && (
              <Button
                variant="outline"
                className="w-full justify-center gap-2"
                disabled={expandingNodeId === selectedPositioned.node.id}
                onClick={() => {
                  setExpandedIds((prev) => new Set(prev).add(selectedPositioned.node.id))
                  onExpandNode(selectedPositioned.node.id)
                }}
              >
                {expandingNodeId === selectedPositioned.node.id ? (
                  <>
                    <LoadingSpinner size="sm" label="Expanding subtopics" />
                    Expanding Subtopics...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4 text-primary" />
                    Expand Deeper with AI
                  </>
                )}
              </Button>
            )}
            <Link href={tutorQueryHref} className="block">
              <Button className="w-full justify-center gap-2">
                <BotMessageSquare className="h-4 w-4" />
                Ask AI Tutor about this Node
              </Button>
            </Link>
          </div>
        )}
      </div>
    </div>
  )
}
