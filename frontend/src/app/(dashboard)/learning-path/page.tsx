'use client'

import { useState } from 'react'
import Link from 'next/link'
import { useQueryClient } from '@tanstack/react-query'
import { ArrowRight, CheckCircle2, Compass, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { novaApi } from '@/lib/api/novastudy'
import { useCompleteRecommendation, useLearningPath, useSubjects } from '@/lib/hooks/use-novastudy'
import { formatApiError } from '@/lib/utils/error-handler'
import { MasteryBadge, PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { LoadingState } from '@/components/common/LoadingState'
import { ProcessingStatus } from '@/components/common/ProcessingStatus'
import { progressManager } from '@/services/progress/progressManager'
import { runTrackedOperation } from '@/services/progress/runTrackedOperation'
import { useOperationProgress } from '@/services/progress/useOperationProgress'
import { createOperationId, isTerminalLifecycle } from '@/services/progress/progressTypes'

export default function LearningPathPage() {
  const qc = useQueryClient()
  const { data: subjects } = useSubjects()
  const [subjectId, setSubjectId] = useState<string>('all')
  const activeSubjectId = subjectId === 'all' ? undefined : subjectId
  const { data, isLoading } = useLearningPath(activeSubjectId)
  const completeMutation = useCompleteRecommendation()
  const [refreshing, setRefreshing] = useState(false)
  const [pathOpId, setPathOpId] = useState<string | null>(null)
  const pathOp = useOperationProgress(pathOpId)

  const handleRefresh = async () => {
    setRefreshing(true)
    const opId = createOperationId('path')
    setPathOpId(opId)
    try {
      await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'learning_path',
          title: 'Refreshing adaptive learning path',
          stageLabel: 'Analyzing study history',
        },
        ({ operationId, signal }) =>
          novaApi.getLearningPath(activeSubjectId, true, { operationId, signal }),
        {
          stageLabel: 'Learning path updated',
        },
      )
      qc.invalidateQueries({ queryKey: ['learning-path'] })
      toast.success('Learning path updated')
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setRefreshing(false)
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title="Adaptive Learning Path"
        description="Personalized next-step activities ranked by mastery, prerequisites, mistakes, and revision spacing."
        actions={
          <>
            <Select value={subjectId} onValueChange={setSubjectId}>
              <SelectTrigger className="w-44">
                <SelectValue placeholder="All subjects" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Subjects</SelectItem>
                {(subjects || []).map((s) => (
                  <SelectItem key={s.id} value={s.id}>
                    {s.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="outline" size="sm" onClick={handleRefresh} disabled={refreshing}>
              <RefreshCw className={`h-4 w-4 mr-1.5 ${refreshing ? 'animate-spin' : ''}`} />
              Refresh Path
            </Button>
          </>
        }
      />

      {pathOp && (
        <ProcessingStatus
          state={pathOp}
          compact
          onCancel={() => progressManager.cancelOperation(pathOp.operationId)}
          onRetry={pathOp.lifecycle === 'failed' ? () => void handleRefresh() : undefined}
          onDismiss={
            isTerminalLifecycle(pathOp.lifecycle)
              ? () => setPathOpId(null)
              : undefined
          }
        />
      )}

      {isLoading || !data ? (
        <LoadingState
          label="Loading learning path..."
          description="Prioritizing recommended topics and review tasks."
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base font-display flex items-center gap-2">
                <Compass className="h-4 w-4 text-primary" />
                Priority Recommendations
              </CardTitle>
              <CardDescription>
                Each recommendation includes why it was chosen for your current knowledge state
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {data.recommended.length === 0 ? (
                <p className="text-sm text-muted-foreground py-8 text-center">
                  Add concepts to a subject or upload materials to receive tailored recommendations.
                </p>
              ) : (
                data.recommended.map((rec) => {
                  const isTutorActivity =
                    rec.activity_type === 'ask_tutor' || rec.activity_type === 'learn_concept'
                  const launchParams = new URLSearchParams({ subjectId: rec.subject_id })
                  if (rec.concept_name) {
                    launchParams.set(isTutorActivity ? 'prompt' : 'topic', rec.concept_name)
                  }
                  const launchHref = `${isTutorActivity ? '/tutor' : '/assessments'}?${launchParams.toString()}`
                  return (
                    <div
                      key={rec.id}
                      className="rounded-lg border border-border p-4 space-y-3 bg-background/50"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Badge variant="secondary" className="text-[11px] uppercase">
                            {rec.activity_type.replace('_', ' ')}
                          </Badge>
                          {rec.subject_name && (
                            <span className="text-xs text-muted-foreground">{rec.subject_name}</span>
                          )}
                          {rec.mastery_level && <MasteryBadge level={rec.mastery_level} />}
                        </div>
                        <span className="text-xs font-mono text-muted-foreground">
                          Priority {Math.round(rec.priority_score * 100)}
                        </span>
                      </div>

                      <div>
                        <h3 className="text-sm font-semibold text-foreground">{rec.title}</h3>
                        <p className="text-xs text-muted-foreground mt-1">{rec.reason}</p>
                      </div>

                      <div className="flex items-center gap-2 pt-1">
                        <Link href={launchHref}>
                          <Button size="sm">
                            Launch Activity <ArrowRight className="h-3.5 w-3.5 ml-1.5" />
                          </Button>
                        </Link>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={completeMutation.isPending}
                          onClick={() => completeMutation.mutate(rec.id)}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                          Mark Complete
                        </Button>
                      </div>
                    </div>
                  )
                })
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base font-display">Completed Activities</CardTitle>
              <CardDescription>Recent steps finished along your path</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {data.completed.length === 0 ? (
                <p className="text-xs text-muted-foreground py-6 text-center">
                  No completed recommendations yet.
                </p>
              ) : (
                data.completed.map((item) => (
                  <div key={item.id} className="rounded-md border border-border p-3 space-y-1">
                    <div className="flex items-center gap-1.5 text-emerald text-xs font-medium">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      <span>{item.title}</span>
                    </div>
                    <p className="text-[11px] text-muted-foreground">{item.subject_name}</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
