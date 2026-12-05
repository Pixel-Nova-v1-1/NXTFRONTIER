'use client'

import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Play, Sparkles, XCircle } from 'lucide-react'
import { toast } from 'sonner'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { useMaterials, useSubjects } from '@/lib/hooks/use-novastudy'
import { formatApiError } from '@/lib/utils/error-handler'
import type { QuizDetail, QuizSubmitResponse } from '@/lib/types/novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'
import { Checkbox } from '@/components/ui/checkbox'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { ProcessingStatus } from '@/components/common/ProcessingStatus'
import { progressManager } from '@/services/progress/progressManager'
import { runTrackedOperation } from '@/services/progress/runTrackedOperation'
import { useOperationProgress } from '@/services/progress/useOperationProgress'
import { createOperationId, isTerminalLifecycle } from '@/services/progress/progressTypes'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

export default function AssessmentsPage() {
  const qc = useQueryClient()
  const { data: subjects } = useSubjects()

  const [subjectId, setSubjectId] = useState<string>('')
  const effectiveSubjectId = subjectId || subjects?.[0]?.id || ''
  const { data: materials } = useMaterials(effectiveSubjectId || undefined)

  const [materialId, setMaterialId] = useState<string>('all')
  const [topic, setTopic] = useState('')
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium')
  const [numQuestions, setNumQuestions] = useState<number>(5)
  const [selectedTypes, setSelectedTypes] = useState<
    Array<'mcq' | 'true_false' | 'short_answer'>
  >(['mcq', 'true_false'])

  const [generating, setGenerating] = useState(false)
  const [activeQuiz, setActiveQuiz] = useState<QuizDetail | null>(null)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const startedAtRef = useRef<number>(0)
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState<QuizSubmitResponse | null>(null)
  const [generateOpId, setGenerateOpId] = useState<string | null>(null)
  const [submitOpId, setSubmitOpId] = useState<string | null>(null)
  const generateOp = useOperationProgress(generateOpId)
  const submitOp = useOperationProgress(submitOpId)

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const requestedSubjectId = params.get('subjectId')
    const requestedTopic = params.get('topic')
    const timeoutId = window.setTimeout(() => {
      if (requestedSubjectId) setSubjectId(requestedSubjectId)
      if (requestedTopic) setTopic(requestedTopic)
    }, 0)
    return () => window.clearTimeout(timeoutId)
  }, [])

  const { data: quizzes } = useQuery({
    queryKey: QUERY_KEYS.quizzes(effectiveSubjectId || undefined),
    queryFn: () => novaApi.listQuizzes(effectiveSubjectId || undefined),
  })

  const { data: attempts } = useQuery({
    queryKey: QUERY_KEYS.attempts(effectiveSubjectId || undefined),
    queryFn: () => novaApi.listAttempts(effectiveSubjectId || undefined),
  })

  const toggleType = (qt: 'mcq' | 'true_false' | 'short_answer') => {
    setSelectedTypes((prev) =>
      prev.includes(qt) ? (prev.length > 1 ? prev.filter((t) => t !== qt) : prev) : [...prev, qt]
    )
  }

  const handleGenerate = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!effectiveSubjectId) {
      toast.error('Please create a subject first.')
      return
    }
    setGenerating(true)
    setResult(null)
    const opId = createOperationId('quiz')
    setGenerateOpId(opId)
    try {
      const quiz = await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'quiz_generation',
          title: 'Generating adaptive quiz',
          stageLabel: 'Analyzing study materials',
        },
        ({ operationId, signal }) =>
          novaApi.generateQuiz(
            {
              subject_id: effectiveSubjectId,
              material_id: materialId === 'all' ? null : materialId,
              topic: topic.trim() || null,
              difficulty,
              num_questions: numQuestions,
              question_types: selectedTypes,
              operation_id: operationId,
            },
            { signal },
          ),
        {
          stageLabel: 'Quiz ready',
          getResultId: (q) => q.id,
        },
      )
      setActiveQuiz(quiz)
      setAnswers({})
      startedAtRef.current = new Date().getTime()
      qc.invalidateQueries({ queryKey: ['quizzes'] })
      toast.success(`Generated ${quiz.question_count} questions`)
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setGenerating(false)
    }
  }

  const handleOpenQuiz = async (quizId: string) => {
    try {
      const detail = await novaApi.getQuiz(quizId)
      setActiveQuiz(detail)
      setAnswers({})
      setResult(null)
      startedAtRef.current = new Date().getTime()
    } catch (err) {
      toast.error(formatApiError(err))
    }
  }

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!activeQuiz) return
    setSubmitting(true)
    const opId = createOperationId('eval')
    setSubmitOpId(opId)
    try {
      const elapsed = startedAtRef.current
        ? Math.max(1, Math.round((new Date().getTime() - startedAtRef.current) / 1000))
        : 1
      const payload = activeQuiz.questions.map((q) => ({
        question_id: q.id,
        student_answer: answers[q.id] || '',
      }))
      const res = await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'answer_evaluation',
          title: 'Evaluating quiz answers',
          stageLabel: 'Submitting answers',
        },
        ({ operationId, signal }) =>
          novaApi.submitQuiz(
            activeQuiz.id,
            {
              answers: payload,
              time_taken_seconds: elapsed,
              operation_id: operationId,
            },
            { signal },
          ),
        {
          stageLabel: 'Evaluation complete',
          getResultId: (r) => r.attempt_id,
        },
      )
      setResult(res)
      qc.invalidateQueries({ queryKey: ['attempts'] })
      qc.invalidateQueries({ queryKey: ['quizzes'] })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      qc.invalidateQueries({ queryKey: ['knowledge-map'] })
      qc.invalidateQueries({ queryKey: ['learning-path'] })
      qc.invalidateQueries({ queryKey: ['subjects'] })
      toast.success(`Scored ${res.score_percent}% (${res.correct_count}/${res.total_questions})`)
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title="Assessments"
        description="Generate material-grounded quizzes, test your understanding, and track concept mastery."
      />

      {/* Quiz Generator */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base font-display flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-primary" />
            Generate Adaptive Quiz
          </CardTitle>
          <CardDescription>
            Choose a subject, optional study material, difficulty, and question types.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleGenerate} className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-4 items-end">
            <div className="space-y-1.5">
              <Label>Subject</Label>
              <Select value={effectiveSubjectId} onValueChange={setSubjectId}>
                <SelectTrigger>
                  <SelectValue placeholder="Select subject..." />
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

            <div className="space-y-1.5">
              <Label>Material</Label>
              <Select value={materialId} onValueChange={setMaterialId}>
                <SelectTrigger>
                  <SelectValue placeholder="All materials" />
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

            <div className="space-y-1.5">
              <Label>Focus Topic (optional)</Label>
              <Input
                placeholder="e.g., Derivatives"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>Difficulty</Label>
              <Select
                value={difficulty}
                onValueChange={(v) => setDifficulty(v as 'easy' | 'medium' | 'hard')}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="easy">Easy</SelectItem>
                  <SelectItem value="medium">Medium</SelectItem>
                  <SelectItem value="hard">Hard</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>Questions</Label>
              <Select
                value={String(numQuestions)}
                onValueChange={(v) => setNumQuestions(Number(v))}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[3, 5, 8, 10].map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n} questions
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <Button type="submit" disabled={generating || !effectiveSubjectId}>
              {generating ? 'Generating...' : 'Generate Quiz'}
            </Button>

            <div className="md:col-span-3 lg:col-span-6 flex flex-wrap items-center gap-4 pt-1">
              <span className="text-xs font-medium text-muted-foreground">Question Types:</span>
              {([
                { id: 'mcq', label: 'Multiple Choice' },
                { id: 'true_false', label: 'True / False' },
                { id: 'short_answer', label: 'Short Answer' },
              ] as const).map((qt) => (
                <label key={qt.id} className="flex items-center gap-2 text-xs cursor-pointer">
                  <Checkbox
                    checked={selectedTypes.includes(qt.id)}
                    onCheckedChange={() => toggleType(qt.id)}
                  />
                  <span>{qt.label}</span>
                </label>
              ))}
            </div>
          </form>
          {generateOp && (
            <div className="mt-4">
              <ProcessingStatus
                state={generateOp}
                compact
                onCancel={() => progressManager.cancelOperation(generateOp.operationId)}
                onRetry={generateOp.lifecycle === 'failed' ? () => void handleGenerate() : undefined}
                onDismiss={
                  isTerminalLifecycle(generateOp.lifecycle)
                    ? () => setGenerateOpId(null)
                    : undefined
                }
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Active Quiz or Results */}
      {activeQuiz && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle className="font-display">{activeQuiz.title}</CardTitle>
                <CardDescription>
                  {activeQuiz.question_count} question(s) · {activeQuiz.difficulty} difficulty
                </CardDescription>
              </div>
              {result && (
                <Badge className="text-sm font-mono px-3 py-1">
                  Score: {result.score_percent}% ({result.correct_count}/{result.total_questions})
                </Badge>
              )}
            </div>
          </CardHeader>
          <CardContent>
            {result ? (
              <div className="space-y-4">
                {result.results.map((item, idx) => (
                  <div
                    key={item.question_id}
                    className={`rounded-lg border p-4 space-y-2 ${
                      item.is_correct
                        ? 'border-emerald/40 bg-emerald-tint/20'
                        : 'border-destructive/40 bg-destructive-tint/20'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <p className="text-sm font-semibold">
                        {idx + 1}. {item.prompt}
                      </p>
                      {item.is_correct ? (
                        <CheckCircle2 className="h-5 w-5 text-emerald shrink-0" />
                      ) : (
                        <XCircle className="h-5 w-5 text-destructive shrink-0" />
                      )}
                    </div>
                    <div className="text-xs space-y-1">
                      <p>
                        <strong>Your answer:</strong> {item.student_answer || '(blank)'}
                      </p>
                      {!item.is_correct && (
                        <p>
                          <strong>Correct answer:</strong> {item.correct_answer}
                        </p>
                      )}
                      <p className="text-muted-foreground pt-1">{item.feedback || item.explanation}</p>
                      {item.source_reference && (
                        <p className="text-teal font-mono text-[11px]">
                          Source: {item.source_reference}
                        </p>
                      )}
                    </div>
                  </div>
                ))}
                <Button variant="outline" onClick={() => setActiveQuiz(null)}>
                  Close Review
                </Button>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-6">
                {activeQuiz.questions.map((q, idx) => (
                  <div key={q.id} className="rounded-lg border border-border p-4 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold">
                        {idx + 1}. {q.prompt}
                      </p>
                      <Badge variant="outline" className="text-[11px] uppercase shrink-0">
                        {q.question_type.replace('_', ' ')}
                      </Badge>
                    </div>

                    {q.question_type === 'short_answer' ? (
                      <Textarea
                        placeholder="Write your answer..."
                        value={answers[q.id] || ''}
                        onChange={(e) =>
                          setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))
                        }
                        rows={3}
                      />
                    ) : (
                      <RadioGroup
                        value={answers[q.id] || ''}
                        onValueChange={(val) =>
                          setAnswers((prev) => ({ ...prev, [q.id]: val }))
                        }
                        className="space-y-2"
                      >
                        {q.options.map((opt) => (
                          <label
                            key={opt}
                            className="flex items-center gap-2.5 rounded-md border border-border p-2.5 text-sm cursor-pointer hover:bg-muted/40"
                          >
                            <RadioGroupItem value={opt} id={`${q.id}-${opt}`} />
                            <span>{opt}</span>
                          </label>
                        ))}
                      </RadioGroup>
                    )}

                    {q.source_reference && (
                      <p className="text-[11px] text-muted-foreground font-mono">
                        Reference: {q.source_reference}
                      </p>
                    )}
                  </div>
                ))}
                {submitOp && (
                  <ProcessingStatus
                    state={submitOp}
                    compact
                    onCancel={() => progressManager.cancelOperation(submitOp.operationId)}
                    onRetry={submitOp.lifecycle === 'failed' ? () => void handleSubmit() : undefined}
                    onDismiss={
                      isTerminalLifecycle(submitOp.lifecycle)
                        ? () => setSubmitOpId(null)
                        : undefined
                    }
                  />
                )}
                <div className="flex items-center gap-3">
                  <Button type="submit" disabled={submitting}>
                    {submitting ? 'Evaluating...' : 'Submit Assessment'}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => setActiveQuiz(null)}
                  >
                    Cancel
                  </Button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>
      )}

      {/* Saved Quizzes & Attempt History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base font-display">Available Quizzes</CardTitle>
            <CardDescription>Retake or launch generated assessments</CardDescription>
          </CardHeader>
          <CardContent>
            {!quizzes || quizzes.length === 0 ? (
              <p className="text-sm text-muted-foreground py-6 text-center">
                No quizzes generated yet. Use the generator above to create one.
              </p>
            ) : (
              <div className="space-y-2.5">
                {quizzes.map((qz) => (
                  <div
                    key={qz.id}
                    className="flex items-center justify-between gap-3 rounded-lg border border-border p-3"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{qz.title}</p>
                      <p className="text-xs text-muted-foreground">
                        {qz.subject_name} · {qz.question_count} Qs · {qz.difficulty}
                        {qz.best_score != null ? ` · Best: ${qz.best_score}%` : ''}
                      </p>
                    </div>
                    <Button size="sm" variant="outline" onClick={() => handleOpenQuiz(qz.id)}>
                      <Play className="h-3.5 w-3.5 mr-1" />
                      Take
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base font-display">Attempt History</CardTitle>
            <CardDescription>Recent submitted assessment scores</CardDescription>
          </CardHeader>
          <CardContent>
            {!attempts || attempts.length === 0 ? (
              <p className="text-sm text-muted-foreground py-6 text-center">
                No attempts recorded yet.
              </p>
            ) : (
              <div className="space-y-2.5">
                {attempts.map((att) => (
                  <div
                    key={att.id}
                    className="flex items-center justify-between rounded-lg border border-border p-3"
                  >
                    <div>
                      <p className="text-sm font-medium">{att.quiz_title}</p>
                      <p className="text-xs text-muted-foreground">
                        {att.subject_name} · {att.correct_count}/{att.total_questions} · {att.time_taken_seconds}s
                      </p>
                    </div>
                    <Badge variant="outline" className="font-mono">
                      {att.score_percent}%
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
