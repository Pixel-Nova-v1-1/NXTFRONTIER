'use client'

import { useState } from 'react'
import { AlertCircle, BotMessageSquare, CheckSquare, TrendingUp } from 'lucide-react'
import { useHistory, useSubjects } from '@/lib/hooks/use-novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { LoadingState } from '@/components/common/LoadingState'

export default function LearningHistoryPage() {
  const { data: subjects } = useSubjects()
  const [subjectId, setSubjectId] = useState<string>('all')
  const activeSubjectId = subjectId === 'all' ? undefined : subjectId
  const { data, isLoading } = useHistory(activeSubjectId)

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title="Learning History"
        description="Review assessment trends, tutor study sessions, and recurring mistake patterns over time."
        actions={
          <Select value={subjectId} onValueChange={setSubjectId}>
            <SelectTrigger className="w-48">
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
        }
      />

      {isLoading || !data ? (
        <LoadingState
          label="Loading learning history..."
          description="Fetching quiz score progression and study session logs."
        />
      ) : (
        <>
          {/* Progress Timeline Chart */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base font-display flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-primary" />
                Assessment Score Progression
              </CardTitle>
              <CardDescription>Chronological performance across completed quizzes</CardDescription>
            </CardHeader>
            <CardContent>
              {data.progress_timeline.length === 0 ? (
                <p className="text-sm text-muted-foreground py-6 text-center">
                  Complete assessments to visualize your score trend over time.
                </p>
              ) : (
                <div className="flex items-end gap-3 h-40 pt-4 border-b border-border pb-2 overflow-x-auto">
                  {data.progress_timeline.map((pt, idx) => (
                    <div key={idx} className="flex flex-col items-center gap-1.5 min-w-[64px]">
                      <span className="text-xs font-mono font-semibold">
                        {pt.score_percent}%
                      </span>
                      <div className="w-8 bg-muted rounded-t h-24 flex items-end overflow-hidden">
                        <div
                          className="w-full bg-primary rounded-t transition-all"
                          style={{ height: `${Math.max(8, pt.score_percent)}%` }}
                        />
                      </div>
                      <span className="text-[10px] text-muted-foreground truncate max-w-[70px]">
                        {pt.quiz_title}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-base font-display flex items-center gap-2">
                  <CheckSquare className="h-4 w-4 text-emerald" />
                  Quiz History
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {data.quiz_history.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No quizzes attempted yet.</p>
                ) : (
                  data.quiz_history.map((q) => (
                    <div key={q.id} className="rounded border border-border p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium truncate">{q.quiz_title}</span>
                        <Badge variant="outline" className="font-mono">
                          {q.score_percent}%
                        </Badge>
                      </div>
                      <p className="text-muted-foreground">
                        {q.subject_name} · {q.correct_count}/{q.total_questions} · {q.difficulty}
                      </p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base font-display flex items-center gap-2">
                  <BotMessageSquare className="h-4 w-4 text-teal" />
                  Tutor Study Sessions
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {data.study_sessions.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No study sessions yet.</p>
                ) : (
                  data.study_sessions.map((s) => (
                    <div key={s.id} className="rounded border border-border p-3 text-xs space-y-1">
                      <p className="font-medium truncate">{s.title}</p>
                      <p className="text-muted-foreground">
                        {s.subject_name || 'General'} · {s.message_count} messages · {s.explanation_depth}
                      </p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base font-display flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 text-destructive" />
                  Recurring Mistakes
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {data.recurring_mistakes.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No recurring mistakes recorded.</p>
                ) : (
                  data.recurring_mistakes.map((m) => (
                    <div key={m.id} className="rounded border border-border p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{m.concept_name}</span>
                        <Badge variant="outline" className="text-[10px] font-mono">
                          {m.occurrence_count}x
                        </Badge>
                      </div>
                      <p className="text-muted-foreground">{m.misconception_summary}</p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
