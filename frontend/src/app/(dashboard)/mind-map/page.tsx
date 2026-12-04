'use client'

import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { GitFork, Sparkles, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { useMaterials, useSubjects } from '@/lib/hooks/use-novastudy'
import { formatApiError } from '@/lib/utils/error-handler'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { InteractiveMindMap } from '@/components/mind-map/InteractiveMindMap'
import { ProcessingStatus } from '@/components/common/ProcessingStatus'
import { LoadingState } from '@/components/common/LoadingState'
import { progressManager } from '@/services/progress/progressManager'
import { runTrackedOperation } from '@/services/progress/runTrackedOperation'
import { useOperationProgress } from '@/services/progress/useOperationProgress'
import { createOperationId, isTerminalLifecycle } from '@/services/progress/progressTypes'
import { cn } from '@/lib/utils'

export default function MindMapPage() {
  const qc = useQueryClient()
  const { data: subjects, isLoading: loadingSubjects } = useSubjects()

  const [subjectId, setSubjectId] = useState<string>('')
  const [materialId, setMaterialId] = useState<string>('all')
  const [focusTopic, setFocusTopic] = useState<string>('')
  const [selectedMapId, setSelectedMapId] = useState<string | null>(null)
  const [generating, setGenerating] = useState(false)
  const [expandingNodeId, setExpandingNodeId] = useState<string | null>(null)
  const [mapOpId, setMapOpId] = useState<string | null>(null)
  const mapOp = useOperationProgress(mapOpId)

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      const qSub = params.get('subjectId')
      const qMat = params.get('materialId')
      if (qSub) setSubjectId(qSub)
      if (qMat) setMaterialId(qMat)
    }
  }, [])

  useEffect(() => {
    if (!subjectId && subjects && subjects.length > 0) {
      setSubjectId(subjects[0].id)
    }
  }, [subjects, subjectId])

  const { data: materials } = useMaterials(subjectId || undefined)
  const activeMaterialId = materialId === 'all' ? undefined : materialId

  const { data: mindMaps, isLoading: loadingMaps } = useQuery({
    queryKey: QUERY_KEYS.mindMaps(subjectId || undefined, activeMaterialId),
    queryFn: () => novaApi.listMindMaps(subjectId || undefined, activeMaterialId),
    enabled: Boolean(subjectId),
  })

  useEffect(() => {
    if (mindMaps && mindMaps.length > 0) {
      if (!selectedMapId || !mindMaps.some((m) => m.id === selectedMapId)) {
        setSelectedMapId(mindMaps[0].id)
      }
    } else {
      setSelectedMapId(null)
    }
  }, [mindMaps, selectedMapId])

  const { data: activeMap, isLoading: loadingDetail } = useQuery({
    queryKey: QUERY_KEYS.mindMap(selectedMapId || 'none'),
    queryFn: () => novaApi.getMindMap(selectedMapId!),
    enabled: Boolean(selectedMapId),
  })

  const handleGenerate = async () => {
    if (!subjectId) {
      toast.error('Please create or select a subject first.')
      return
    }
    setGenerating(true)
    const opId = createOperationId('map')
    setMapOpId(opId)
    try {
      const created = await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'mind_map',
          title: 'Generating mind map',
          stageLabel: 'Gathering study excerpts',
        },
        ({ operationId, signal }) =>
          novaApi.generateMindMap(
            {
              subject_id: subjectId,
              material_id: activeMaterialId ?? null,
              focus_topic: focusTopic.trim() || null,
              operation_id: operationId,
            },
            { signal },
          ),
        {
          stageLabel: 'Mind map ready',
          getResultId: (m) => m.id,
        },
      )
      await qc.invalidateQueries({ queryKey: ['mind-maps'] })
      setSelectedMapId(created.id)
      qc.setQueryData(QUERY_KEYS.mindMap(created.id), created)
      toast.success(`Generated mind map "${created.title}" (${created.node_count} nodes).`)
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setGenerating(false)
    }
  }

  const handleExpandNode = async (nodeId: string) => {
    if (!selectedMapId) return
    setExpandingNodeId(nodeId)
    const opId = createOperationId('mapexp')
    setMapOpId(opId)
    try {
      const updated = await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'mind_map_expand',
          title: 'Expanding mind map branch',
          stageLabel: 'Retrieving deeper study excerpts',
        },
        ({ operationId, signal }) =>
          novaApi.expandMindMapNode(selectedMapId, nodeId, { operationId, signal }),
        {
          stageLabel: 'Branch expanded',
          getResultId: (m) => m.id,
        },
      )
      qc.setQueryData(QUERY_KEYS.mindMap(updated.id), updated)
      await qc.invalidateQueries({ queryKey: ['mind-maps'] })
      toast.success('Added new sub-branches from your study materials.')
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setExpandingNodeId(null)
    }
  }

  const handleDeleteMap = async (id: string) => {
    try {
      await novaApi.deleteMindMap(id)
      if (selectedMapId === id) setSelectedMapId(null)
      await qc.invalidateQueries({ queryKey: ['mind-maps'] })
      toast.success('Deleted mind map.')
    } catch (err) {
      toast.error(formatApiError(err))
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-5">
      <PageHeader
        title="Interactive Mind Maps"
        description="NotebookLM-style collapsible visual maps grounded in your uploaded notes, handwritten pages, and concepts."
      />

      {/* Generator Controls */}
      <Card>
        <CardContent className="pt-5">
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
            <div className="md:col-span-3 min-w-0 space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Subject</label>
              <Select
                value={subjectId}
                onValueChange={(val) => {
                  setSubjectId(val)
                  setMaterialId('all')
                  setSelectedMapId(null)
                }}
              >
                <SelectTrigger>
                  <SelectValue placeholder={loadingSubjects ? 'Loading...' : 'Select subject'} />
                </SelectTrigger>
                <SelectContent>
                  {(subjects || []).map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="md:col-span-3 min-w-0 space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Source Material</label>
              <Select value={materialId} onValueChange={setMaterialId}>
                <SelectTrigger>
                  <SelectValue placeholder="All subject materials" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Subject Materials</SelectItem>
                  {(materials || []).map((m) => (
                    <SelectItem key={m.id} value={m.id}>
                      {m.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="md:col-span-4 space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Focus Topic (optional)
              </label>
              <Input
                value={focusTopic}
                onChange={(e) => setFocusTopic(e.target.value)}
                placeholder="e.g., Supervised Learning or Eigenvectors"
              />
            </div>

            <div className="md:col-span-2">
              <Button
                className="w-full gap-1.5"
                disabled={generating || !subjectId}
                onClick={handleGenerate}
              >
                {generating ? (
                  <>
                    <LoadingSpinner size="sm" label="Generating mind map" />
                    Mapping...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" />
                    Generate Map
                  </>
                )}
              </Button>
            </div>
          </div>

          {/* Saved Mind Maps Selector */}
          {mindMaps && mindMaps.length > 0 && (
            <div className="mt-4 pt-4 border-t border-border flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-muted-foreground mr-1">Saved Maps:</span>
              {mindMaps.map((m) => {
                const isActive = m.id === selectedMapId
                return (
                  <div
                    key={m.id}
                    className={cn(
                      'inline-flex items-center gap-1.5 rounded-full border pl-3 pr-1.5 py-1 text-xs transition-colors',
                      isActive
                        ? 'border-primary bg-primary/10 text-primary font-medium'
                        : 'border-border bg-background hover:bg-muted/60'
                    )}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedMapId(m.id)}
                      className="flex items-center gap-1.5"
                    >
                      <GitFork className="h-3 w-3" />
                      <span className="max-w-[180px] truncate">{m.title}</span>
                      <Badge variant="secondary" className="text-[10px] h-4 px-1.5 font-mono">
                        {m.node_count}
                      </Badge>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteMap(m.id)}
                      className="p-0.5 rounded-full text-muted-foreground hover:text-destructive"
                      title="Delete mind map"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                )
              })}
            </div>
          )}

          {mapOp && (
            <div className="mt-4">
              <ProcessingStatus
                state={mapOp}
                compact
                onCancel={() => progressManager.cancelOperation(mapOp.operationId)}
                onRetry={
                  mapOp.lifecycle === 'failed' && mapOp.operationType === 'mind_map'
                    ? () => void handleGenerate()
                    : undefined
                }
                onDismiss={
                  isTerminalLifecycle(mapOp.lifecycle)
                    ? () => setMapOpId(null)
                    : undefined
                }
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Canvas or Empty State */}
      {loadingMaps || loadingDetail ? (
        <LoadingState label="Loading mind map..." description="Preparing interactive nodes and study citations." />
      ) : activeMap?.root_node ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground px-1">
            <span>{activeMap.source_summary}</span>
            {activeMap.provider && (
              <span className="font-mono">
                Generated via {activeMap.provider}
                {activeMap.model ? ` (${activeMap.model})` : ''}
              </span>
            )}
          </div>
          <InteractiveMindMap
            rootNode={activeMap.root_node}
            subjectId={activeMap.subject_id}
            materialId={activeMap.material_id}
            onExpandNode={handleExpandNode}
            expandingNodeId={expandingNodeId}
          />
        </div>
      ) : (
        <Card className="p-12 text-center space-y-3">
          <div className="mx-auto h-12 w-12 rounded-full bg-primary/10 flex items-center justify-center">
            <GitFork className="h-6 w-6 text-primary" />
          </div>
          <h3 className="text-base font-display font-semibold">No Mind Map Generated Yet</h3>
          <p className="text-sm text-muted-foreground max-w-md mx-auto">
            Select a subject or specific study material (including your handwritten notes!) and click{' '}
            <strong>Generate Map</strong> to create an interactive NotebookLM-style concept tree.
          </p>
        </Card>
      )}
    </div>
  )
}
