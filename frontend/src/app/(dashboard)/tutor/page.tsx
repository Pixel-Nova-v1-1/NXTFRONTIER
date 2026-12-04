'use client'

import { useState, useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BookOpen,
  BotMessageSquare,
  CheckCircle2,
  Plus,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { useMaterials, useSubjects } from '@/lib/hooks/use-novastudy'
import { formatApiError } from '@/lib/utils/error-handler'
import type { TutorMessage } from '@/lib/types/novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { ProcessingStatus } from '@/components/common/ProcessingStatus'
import { progressManager } from '@/services/progress/progressManager'
import { runTrackedOperation } from '@/services/progress/runTrackedOperation'
import { useOperationProgress } from '@/services/progress/useOperationProgress'
import { createOperationId, isTerminalLifecycle } from '@/services/progress/progressTypes'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { MarkdownRenderer } from '@/components/ui/markdown-renderer'

export default function TutorPage() {
  const qc = useQueryClient()
  const { data: subjects } = useSubjects()

  const [subjectId, setSubjectId] = useState<string>('all')
  const activeSubjectId = subjectId === 'all' ? undefined : subjectId
  const { data: materials } = useMaterials(activeSubjectId)

  const [materialId, setMaterialId] = useState<string>('all')
  const [depth, setDepth] = useState<'simple' | 'standard' | 'detailed'>('standard')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<TutorMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [tutorOpId, setTutorOpId] = useState<string | null>(null)
  const [lastPrompt, setLastPrompt] = useState<string>('')
  const tutorOp = useOperationProgress(tutorOpId)

  const { data: sessions } = useQuery({
    queryKey: QUERY_KEYS.tutorSessions(activeSubjectId),
    queryFn: () => novaApi.listTutorSessions(activeSubjectId),
  })

  useEffect(() => {
    if (typeof window === 'undefined') return
    const params = new URLSearchParams(window.location.search)
    const qSub = params.get('subjectId')
    const qMat = params.get('materialId')
    const qPrompt = params.get('prompt')
    if (qSub) setSubjectId(qSub)
    if (qMat) setTimeout(() => setMaterialId(qMat), 0)
    if (qPrompt) setInput(qPrompt)
  }, [])

  const loadSession = async (id: string) => {
    try {
      const detail = await novaApi.getTutorSession(id)
      setSessionId(detail.id)
      setMessages(detail.messages || [])
      if (detail.subject_id) setSubjectId(detail.subject_id)
      setMaterialId(detail.material_id || 'all')
      setDepth(detail.explanation_depth || 'standard')
    } catch (err) {
      toast.error(formatApiError(err))
    }
  }

  const startNewSession = () => {
    setSessionId(null)
    setMessages([])
  }

  const sendMessage = async (textOverride?: string) => {
    const content = (textOverride ?? input).trim()
    if (!content || sending) return

    setLastPrompt(content)
    const userMsg: TutorMessage = {
      role: 'user',
      content,
      timestamp: new Date().toISOString(),
    }
    setMessages((prev) => [...prev, userMsg])
    if (!textOverride) setInput('')
    setSending(true)

    const opId = createOperationId('tutor')
    setTutorOpId(opId)

    try {
      const res = await runTrackedOperation(
        {
          operationId: opId,
          operationType: 'tutor',
          title: 'Nova Study AI Tutor',
          stageLabel: 'Retrieving study material',
        },
        ({ operationId, signal }) =>
          novaApi.sendTutorMessage(
            {
              message: content,
              subject_id: activeSubjectId || null,
              material_id: materialId === 'all' ? null : materialId,
              session_id: sessionId,
              explanation_depth: depth,
              operation_id: operationId,
            },
            { signal },
          ),
        {
          stageLabel: 'Response ready',
          description: 'Grounded explanation added to conversation.',
          getResultId: (r) => r.session_id,
        },
      )
      setSessionId(res.session_id)
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: res.answer,
          citations: res.citations,
          activity_timeline: res.activity_timeline,
          suggested_followups: res.suggested_followups,
          quiz_id: res.generated_quiz?.id || null,
          timestamp: new Date().toISOString(),
        },
      ])
      qc.invalidateQueries({ queryKey: ['tutor-sessions'] })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-5">
      <PageHeader
        title="AI Tutor"
        description="Ask questions grounded in your uploaded study materials with page/slide citations and adaptive explanations."
        actions={
          <Button variant="outline" size="sm" onClick={startNewSession}>
            <Plus className="h-4 w-4 mr-1.5" />
            New Session
          </Button>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        {/* Controls & Session History */}
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm font-display">Study Context</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1">
                <span className="text-xs font-medium text-muted-foreground">Subject</span>
                <Select value={subjectId} onValueChange={setSubjectId}>
                  <SelectTrigger>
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
              </div>

              <div className="space-y-1">
                <span className="text-xs font-medium text-muted-foreground">Material Filter</span>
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

              <div className="space-y-1">
                <span className="text-xs font-medium text-muted-foreground">
                  Explanation Depth
                </span>
                <div className="grid grid-cols-3 gap-1.5">
                  {(['simple', 'standard', 'detailed'] as const).map((mode) => (
                    <Button
                      key={mode}
                      type="button"
                      size="sm"
                      variant={depth === mode ? 'default' : 'outline'}
                      className="text-xs capitalize"
                      onClick={() => setDepth(mode)}
                    >
                      {mode}
                    </Button>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm font-display">Recent Sessions</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 max-h-72 overflow-y-auto">
              {!sessions || sessions.length === 0 ? (
                <p className="text-xs text-muted-foreground">No saved sessions yet.</p>
              ) : (
                sessions.slice(0, 5).map((s) => (
                  <div
                    key={s.id}
                    onClick={() => loadSession(s.id)}
                    className={`cursor-pointer rounded-md border p-2.5 flex items-center justify-between gap-2 text-xs ${
                      sessionId === s.id
                        ? 'border-primary bg-indigo-tint/40'
                        : 'border-border hover:bg-muted/50'
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="font-medium truncate">{s.title}</p>
                      <p className="text-muted-foreground text-[11px]">
                        {s.subject_name || 'General'} · {s.message_count} msgs
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-6 w-6 shrink-0"
                      onClick={async (e) => {
                        e.stopPropagation()
                        await novaApi.deleteTutorSession(s.id)
                        if (sessionId === s.id) startNewSession()
                        qc.invalidateQueries({ queryKey: ['tutor-sessions'] })
                      }}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* Conversation Area */}
        <Card className="lg:col-span-3 flex flex-col min-h-[620px]">
          <CardContent className="flex-1 flex flex-col p-4 sm:p-6 gap-4">
            <div className="flex-1 overflow-y-auto space-y-4 pr-1 max-h-[520px]">
              {messages.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center py-12 space-y-4">
                  <div className="h-12 w-12 rounded-full bg-teal-tint flex items-center justify-center">
                    <BotMessageSquare className="h-6 w-6 text-teal" />
                  </div>
                  <div className="max-w-md space-y-1.5">
                    <h2 className="text-lg font-semibold font-display">
                      Subject-Aware AI Tutor
                    </h2>
                    <p className="text-sm text-muted-foreground">
                      Ask about a concept from your uploaded slides or PDFs, request simpler explanations with analogies, or ask what to study next.
                    </p>
                  </div>
                  <div className="flex flex-wrap justify-center gap-2 max-w-lg">
                    {[
                      'Explain the core concept from my uploaded notes with an example',
                      'What are my weakest concepts right now?',
                      'What should I study next?',
                    ].map((starter) => (
                      <Button
                        key={starter}
                        variant="outline"
                        size="sm"
                        className="text-xs"
                        onClick={() => sendMessage(starter)}
                      >
                        <Sparkles className="h-3.5 w-3.5 mr-1.5 text-teal" />
                        {starter}
                      </Button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg, idx) => (
                  <div
                    key={idx}
                    className={`flex flex-col gap-2 ${
                      msg.role === 'user' ? 'items-end' : 'items-start'
                    }`}
                  >
                    <div
                      className={`max-w-[90%] rounded-xl px-4 py-3 text-sm ${
                        msg.role === 'user'
                          ? 'bg-primary text-primary-foreground'
                          : 'bg-muted/60 border border-border text-foreground'
                      }`}
                    >
                      {msg.role === 'user' ? (
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                      ) : (
                        <MarkdownRenderer>{msg.content}</MarkdownRenderer>
                      )}
                    </div>

                    {/* Tool Activity Summary */}
                    {msg.role === 'assistant' &&
                      msg.activity_timeline &&
                      msg.activity_timeline.length > 0 && (
                        <div className="max-w-[90%] flex flex-wrap gap-1.5">
                          {msg.activity_timeline.map((act, i) => (
                            <Badge
                              key={i}
                              variant="outline"
                              className="text-[11px] font-normal text-muted-foreground gap-1"
                            >
                              <CheckCircle2 className="h-3 w-3 text-teal" />
                              {act.summary}
                            </Badge>
                          ))}
                        </div>
                      )}

                    {/* Grounded Source Citations */}
                    {msg.role === 'assistant' &&
                      msg.citations &&
                      msg.citations.length > 0 && (
                        <div className="max-w-[90%] grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                          {msg.citations.slice(0, 4).map((cit, i) => (
                            <div
                              key={i}
                              className="rounded-md border border-border bg-card p-2.5 text-xs space-y-1"
                            >
                              <div className="flex items-center gap-1.5 font-medium text-teal">
                                <BookOpen className="h-3.5 w-3.5 shrink-0" />
                                <span className="truncate">{cit.citation}</span>
                              </div>
                              <p className="text-muted-foreground line-clamp-2">
                                {cit.excerpt}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}

                    {/* Suggested Follow-ups */}
                    {msg.role === 'assistant' &&
                      msg.suggested_followups &&
                      msg.suggested_followups.length > 0 && (
                        <div className="max-w-[90%] flex flex-wrap gap-1.5 pt-1">
                          {msg.suggested_followups.map((q, i) => (
                            <Button
                              key={i}
                              variant="outline"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => sendMessage(q)}
                            >
                              {q}
                            </Button>
                          ))}
                        </div>
                      )}
                  </div>
                ))
              )}
              {tutorOp && (sending || tutorOp.lifecycle === 'failed') && (
                <ProcessingStatus
                  state={tutorOp}
                  compact
                  onCancel={() => progressManager.cancelOperation(tutorOp.operationId)}
                  onRetry={
                    tutorOp.lifecycle === 'failed' && lastPrompt
                      ? () => void sendMessage(lastPrompt)
                      : undefined
                  }
                  onDismiss={
                    isTerminalLifecycle(tutorOp.lifecycle)
                      ? () => setTutorOpId(null)
                      : undefined
                  }
                />
              )}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault()
                void sendMessage()
              }}
              className="flex gap-2 border-t border-border pt-3"
            >
              <Textarea
                placeholder="Ask a question about your uploaded materials, request a simpler analogy, or ask for a study plan..."
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    void sendMessage()
                  }
                }}
                rows={2}
                className="resize-none"
              />
              <Button type="submit" disabled={sending || !input.trim()} className="self-end">
                <Send className="h-4 w-4" />
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
