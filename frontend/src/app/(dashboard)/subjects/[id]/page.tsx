'use client'

import { useState } from 'react'
import { useParams } from 'next/navigation'
import Link from 'next/link'
import { useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft,
  BotMessageSquare,
  CheckSquare,
  FileText,
  GitBranch,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { useSubject } from '@/lib/hooks/use-novastudy'
import { formatApiError } from '@/lib/utils/error-handler'
import { PageHeader, MasteryBadge } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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

export default function SubjectDetailPage() {
  const params = useParams<{ id: string }>()
  const subjectId = params.id
  const qc = useQueryClient()
  const { data: subject, isLoading } = useSubject(subjectId)

  const [conceptName, setConceptName] = useState('')
  const [conceptDifficulty, setConceptDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium')
  const [addingConcept, setAddingConcept] = useState(false)
  const [extracting, setExtracting] = useState(false)
  const [extractOpId, setExtractOpId] = useState<string | null>(null)
  const extractOp = useOperationProgress(extractOpId)

  const [targetConceptId, setTargetConceptId] = useState('')
  const [prereqConceptId, setPrereqConceptId] = useState('')
  const [addingPrereq, setAddingPrereq] = useState(false)

  const refresh = () => {
    qc.invalidateQueries({ queryKey: QUERY_KEYS.subject(subjectId) })
    qc.invalidateQueries({ queryKey: QUERY_KEYS.subjects })
    qc.invalidateQueries({ queryKey: ['knowledge-map'] })
  }

  const handleAddConcept = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!conceptName.trim()) return
    setAddingConcept(true)
    try {
      await novaApi.createConcept(subjectId, {
        name: conceptName.trim(),
        difficulty: conceptDifficulty,
      })
      setConceptName('')
      refresh()
      toast.success('Concept added')
    } catch (err) {
      toast.error(formatApiError(err))
    } finally {
      setAddingConcept(false)
    }
  }

  const handleExtractConcepts = async () => {
    setExtracting(true)
    const opId = createOperationId('cnc')
    setExtractOpId(opId)
    try {
      const res = await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'concept_extraction',
          title: 'Auto-extracting concepts',
          stageLabel: 'Loading indexed study passages',
        },
        ({ operationId, signal }) =>
          novaApi.extractConcepts(subjectId, undefined, { operationId, signal }),
        {
          stageLabel: 'Concepts extracted',
        },
      )
      refresh()
      toast.success(
        `Extracted ${res.created_concepts?.length ?? 0} concept(s) and ${res.created_prerequisites ?? 0} prerequisite link(s)`
      )
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setExtracting(false)
    }
  }

  const handleAddPrereq = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!targetConceptId || !prereqConceptId || targetConceptId === prereqConceptId) return
    setAddingPrereq(true)
    try {
      await novaApi.addPrerequisite({
        concept_id: targetConceptId,
        prerequisite_concept_id: prereqConceptId,
      })
      setTargetConceptId('')
      setPrereqConceptId('')
      refresh()
      toast.success('Prerequisite relationship saved')
    } catch (err) {
      toast.error(formatApiError(err))
    } finally {
      setAddingPrereq(false)
    }
  }

  if (isLoading || !subject) {
    return (
      <div className="p-6 max-w-4xl mx-auto">
        <LoadingState label="Loading subject details..." description="Fetching materials, concepts, and mastery stats." />
      </div>
    )
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <div className="mb-2">
        <Link
          href="/subjects"
          className="inline-flex items-center text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5 mr-1" />
          Back to My Subjects
        </Link>
      </div>

      <PageHeader
        title={subject.name}
        description={subject.description || 'Manage concepts, prerequisites, and uploaded study materials.'}
        actions={
          <>
            <Link href={`/tutor?subjectId=${subject.id}`}>
              <Button variant="outline" size="sm">
                <BotMessageSquare className="h-4 w-4 mr-2" />
                Tutor
              </Button>
            </Link>
            <Link href={`/assessments?subjectId=${subject.id}`}>
              <Button size="sm">
                <CheckSquare className="h-4 w-4 mr-2" />
                Generate Quiz
              </Button>
            </Link>
          </>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Concepts & Mastery */}
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <CardTitle className="text-base font-display">Concepts & Mastery</CardTitle>
              <CardDescription>
                Topics covered in this subject ({subject.mastery_percent}% overall mastery)
              </CardDescription>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={handleExtractConcepts}
              disabled={extracting || subject.materials.length === 0}
            >
              <Sparkles className="h-4 w-4 mr-1.5" />
              {extracting ? 'Extracting...' : 'Auto-Extract Concepts'}
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            {extractOp && (
              <ProcessingStatus
                state={extractOp}
                compact
                onCancel={() => progressManager.cancelOperation(extractOp.operationId)}
                onRetry={extractOp.lifecycle === 'failed' ? () => void handleExtractConcepts() : undefined}
                onDismiss={
                  isTerminalLifecycle(extractOp.lifecycle)
                    ? () => setExtractOpId(null)
                    : undefined
                }
              />
            )}
            <form onSubmit={handleAddConcept} className="flex flex-col sm:flex-row gap-2">
              <Input
                placeholder="Add concept name (e.g., Eigenvalues)"
                value={conceptName}
                onChange={(e) => setConceptName(e.target.value)}
                className="flex-1"
              />
              <Select
                value={conceptDifficulty}
                onValueChange={(v) => setConceptDifficulty(v as 'easy' | 'medium' | 'hard')}
              >
                <SelectTrigger className="w-full sm:w-32">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="easy">Easy</SelectItem>
                  <SelectItem value="medium">Medium</SelectItem>
                  <SelectItem value="hard">Hard</SelectItem>
                </SelectContent>
              </Select>
              <Button type="submit" disabled={addingConcept || !conceptName.trim()}>
                <Plus className="h-4 w-4 mr-1" />
                Add
              </Button>
            </form>

            {subject.concepts.length === 0 ? (
              <p className="text-sm text-muted-foreground py-6 text-center">
                No concepts defined yet. Add them manually or auto-extract from uploaded materials.
              </p>
            ) : (
              <div className="space-y-2.5">
                {subject.concepts.map((c) => (
                  <div
                    key={c.id}
                    className="flex items-center justify-between gap-4 rounded-lg border border-border p-3"
                  >
                    <div className="flex-1 min-w-0 space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-sm truncate">{c.name}</span>
                        <MasteryBadge level={c.mastery_level} />
                      </div>
                      <Progress value={Math.round(c.mastery_score * 100)} className="h-1.5" />
                      <p className="text-xs text-muted-foreground">
                        {c.attempts_count} attempt(s) · {Math.round(c.accuracy * 100)}% accuracy
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-8 w-8 text-muted-foreground hover:text-destructive"
                      onClick={async () => {
                        await novaApi.deleteConcept(c.id)
                        refresh()
                      }}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Prerequisites & Materials */}
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base font-display flex items-center gap-2">
                <GitBranch className="h-4 w-4 text-primary" />
                Prerequisite Links
              </CardTitle>
              <CardDescription>
                Ensure foundational topics are mastered before advanced ones
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {subject.concepts.length >= 2 && (
                <form onSubmit={handleAddPrereq} className="space-y-2.5">
                  <div className="space-y-1">
                    <Label className="text-xs">Prerequisite Concept</Label>
                    <Select value={prereqConceptId} onValueChange={setPrereqConceptId}>
                      <SelectTrigger>
                        <SelectValue placeholder="Select foundation..." />
                      </SelectTrigger>
                      <SelectContent>
                        {subject.concepts.map((c) => (
                          <SelectItem key={c.id} value={c.id}>
                            {c.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Required For</Label>
                    <Select value={targetConceptId} onValueChange={setTargetConceptId}>
                      <SelectTrigger>
                        <SelectValue placeholder="Select advanced concept..." />
                      </SelectTrigger>
                      <SelectContent>
                        {subject.concepts.map((c) => (
                          <SelectItem key={c.id} value={c.id}>
                            {c.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <Button
                    type="submit"
                    size="sm"
                    variant="outline"
                    className="w-full"
                    disabled={
                      addingPrereq ||
                      !prereqConceptId ||
                      !targetConceptId ||
                      prereqConceptId === targetConceptId
                    }
                  >
                    Link Prerequisite
                  </Button>
                </form>
              )}

              {subject.prerequisites.length === 0 ? (
                <p className="text-xs text-muted-foreground">No prerequisite links yet.</p>
              ) : (
                <div className="space-y-2">
                  {subject.prerequisites.map((edge) => (
                    <div
                      key={edge.id}
                      className="flex items-center justify-between text-xs rounded border border-border p-2.5"
                    >
                      <span>
                        <strong>{edge.prerequisite_name}</strong> → {edge.concept_name}
                      </span>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-6 w-6 text-muted-foreground hover:text-destructive"
                        onClick={async () => {
                          await novaApi.removePrerequisite(edge.id)
                          refresh()
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="text-base font-display">Study Materials</CardTitle>
              <Link href={`/materials?subjectId=${subject.id}`}>
                <Button variant="ghost" size="sm">Upload</Button>
              </Link>
            </CardHeader>
            <CardContent>
              {subject.materials.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No materials uploaded for this subject yet.
                </p>
              ) : (
                <div className="space-y-2">
                  {subject.materials.map((mat) => (
                    <Link
                      key={mat.id}
                      href={`/materials?subjectId=${subject.id}&materialId=${mat.id}`}
                      className="flex items-center justify-between rounded border border-border p-2.5 text-xs hover:bg-muted/50"
                    >
                      <span className="inline-flex items-center gap-2 truncate font-medium">
                        <FileText className="h-3.5 w-3.5 text-primary shrink-0" />
                        <span className="truncate">{mat.title}</span>
                      </span>
                      <span className="text-muted-foreground uppercase font-mono">
                        {mat.file_type}
                      </span>
                    </Link>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
