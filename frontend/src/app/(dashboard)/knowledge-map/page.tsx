'use client'

import { useState } from 'react'
import Link from 'next/link'
import { AlertTriangle, ArrowRight, GitBranch, Network } from 'lucide-react'
import { useKnowledgeMap, useSubjects } from '@/lib/hooks/use-novastudy'
import { MasteryBadge, PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { LoadingState } from '@/components/common/LoadingState'

export default function KnowledgeMapPage() {
  const { data: subjects } = useSubjects()
  const [subjectId, setSubjectId] = useState<string>('all')
  const activeSubjectId = subjectId === 'all' ? undefined : subjectId
  const { data, isLoading } = useKnowledgeMap(activeSubjectId)

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title="Knowledge Map"
        description="Inspect concept-level mastery, prerequisite dependencies, and active knowledge gaps."
        actions={
          <div className="flex items-center gap-2">
            <Link href={activeSubjectId ? `/mind-map?subjectId=${activeSubjectId}` : '/mind-map'}>
              <Button variant="outline" size="sm" className="gap-1.5">
                <GitBranch className="h-3.5 w-3.5 text-primary" />
                Interactive Mind Maps
              </Button>
            </Link>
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
          </div>
        }
      />

      {isLoading || !data ? (
        <LoadingState
          label="Loading knowledge map..."
          description="Mapping concept mastery and prerequisite relationships."
        />
      ) : (
        <>
          {/* Summary counts */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <Card className="p-4">
              <p className="text-xs text-muted-foreground">Mastered</p>
              <p className="text-2xl font-mono font-bold text-emerald mt-1">
                {data.summary.mastered}
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-muted-foreground">Developing</p>
              <p className="text-2xl font-mono font-bold text-amber mt-1">
                {data.summary.developing}
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-muted-foreground">Weak</p>
              <p className="text-2xl font-mono font-bold text-destructive mt-1">
                {data.summary.weak}
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-muted-foreground">Not Started</p>
              <p className="text-2xl font-mono font-bold text-muted-foreground mt-1">
                {data.summary.not_started}
              </p>
            </Card>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Concept Mastery Grid */}
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="text-base font-display flex items-center gap-2">
                  <Network className="h-4 w-4 text-primary" />
                  Concept Mastery Profile
                </CardTitle>
                <CardDescription>
                  Multi-attempt evidence score across tracked concepts
                </CardDescription>
              </CardHeader>
              <CardContent>
                {data.concepts.length === 0 ? (
                  <p className="text-sm text-muted-foreground py-8 text-center">
                    No concepts tracked yet. Add concepts in My Subjects or generate a quiz.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {data.concepts.map((c) => (
                      <div
                        key={c.id}
                        className="rounded-lg border border-border p-3.5 space-y-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-sm font-semibold truncate">{c.name}</p>
                            <p className="text-xs text-muted-foreground">{c.subject_name}</p>
                          </div>
                          <MasteryBadge level={c.mastery_level} />
                        </div>
                        <Progress value={Math.round(c.mastery_score * 100)} className="h-2" />
                        <div className="flex items-center justify-between text-xs text-muted-foreground font-mono">
                          <span>Mastery: {Math.round(c.mastery_score * 100)}%</span>
                          <span>
                            {c.correct_count}/{c.attempts_count} correct
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Knowledge Gaps & Prerequisites */}
            <div className="space-y-6">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base font-display flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-amber" />
                    Detected Learning Gaps
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {data.gaps.length === 0 ? (
                    <p className="text-xs text-muted-foreground">No active knowledge gaps detected.</p>
                  ) : (
                    data.gaps.slice(0, 8).map((g) => (
                      <div key={g.concept_id} className="rounded-lg border border-border p-3 space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-sm font-medium">{g.concept_name}</span>
                          <Badge variant="outline" className="text-[10px] font-mono">
                            Severity {Math.round(g.severity * 100)}%
                          </Badge>
                        </div>
                        <p className="text-xs text-muted-foreground">{g.reason}</p>
                        <div className="flex gap-2 pt-1">
                          <Link href={`/tutor?subjectId=${g.subject_id}`}>
                            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs">
                              Ask Tutor <ArrowRight className="h-3 w-3 ml-1" />
                            </Button>
                          </Link>
                          <Link href={`/assessments?subjectId=${g.subject_id}`}>
                            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs">
                              Practise Quiz
                            </Button>
                          </Link>
                        </div>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base font-display flex items-center gap-2">
                    <GitBranch className="h-4 w-4 text-primary" />
                    Prerequisite Dependencies
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  {data.prerequisites.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No prerequisite relationships configured yet. Add them in a subject workspace.
                    </p>
                  ) : (
                    data.prerequisites.map((edge) => (
                      <div
                        key={edge.id}
                        className="rounded border border-border p-2.5 text-xs flex items-center justify-between"
                      >
                        <span>
                          <strong>{edge.prerequisite_name}</strong> → {edge.concept_name}
                        </span>
                        <Badge variant="secondary" className="text-[10px]">
                          {edge.strength}
                        </Badge>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
