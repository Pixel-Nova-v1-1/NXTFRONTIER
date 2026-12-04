'use client'

import Link from 'next/link'
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  BotMessageSquare,
  CheckCircle2,
  Compass,
  FileText,
  Target,
  TrendingUp,
} from 'lucide-react'
import { useDashboard } from '@/lib/hooks/use-novastudy'
import { PageHeader, MasteryBadge } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Badge } from '@/components/ui/badge'
import { LoadingState } from '@/components/common/LoadingState'

export default function DashboardPage() {
  const { data, isLoading, error } = useDashboard()

  if (isLoading) {
    return (
      <div className="p-6 max-w-4xl mx-auto">
        <LoadingState
          label="Loading your study dashboard..."
          description="Fetching mastery stats, subjects, and recent assessments."
        />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="p-6 max-w-5xl mx-auto">
        <Card className="p-6 text-center">
          <p className="text-sm text-destructive">Failed to load dashboard overview.</p>
        </Card>
      </div>
    )
  }

  const { student, overview, subjects, weak_concepts, recommended_activities, recent_assessments } =
    data

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title={`Welcome back, ${student.name}`}
        description={student.study_goal || 'Track your mastery, close knowledge gaps, and study smarter.'}
        actions={
          <>
            <Link href="/materials">
              <Button variant="outline" size="sm">
                <FileText className="h-4 w-4 mr-2" />
                Upload Material
              </Button>
            </Link>
            <Link href="/tutor">
              <Button size="sm">
                <BotMessageSquare className="h-4 w-4 mr-2" />
                Ask AI Tutor
              </Button>
            </Link>
          </>
        }
      />

      {/* KPI Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Overall Mastery</span>
              <Target className="h-4 w-4 text-primary" />
            </CardDescription>
            <CardTitle className="text-2xl font-mono">
              {overview.average_mastery_percent}%
            </CardTitle>
          </CardHeader>
          <CardContent>
            <Progress value={overview.average_mastery_percent} className="h-2" />
            <p className="text-xs text-muted-foreground mt-2">
              {overview.mastered_count} mastered · {overview.developing_count} developing · {overview.weak_count} weak
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Active Subjects</span>
              <BookOpen className="h-4 w-4 text-teal" />
            </CardDescription>
            <CardTitle className="text-2xl font-mono">{overview.subject_count}</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              {overview.tracked_concepts} concept(s) tracked across your courses
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Assessment Avg</span>
              <TrendingUp className="h-4 w-4 text-emerald" />
            </CardDescription>
            <CardTitle className="text-2xl font-mono">
              {overview.average_assessment_score}%
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              Across {overview.total_assessments} completed quiz attempt(s)
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Knowledge Gaps</span>
              <AlertTriangle className="h-4 w-4 text-amber" />
            </CardDescription>
            <CardTitle className="text-2xl font-mono">{weak_concepts.length}</CardTitle>
          </CardHeader>
          <CardContent>
            <Link
              href="/knowledge-map"
              className="text-xs font-medium text-primary hover:underline inline-flex items-center gap-1"
            >
              Inspect Knowledge Map <ArrowRight className="h-3 w-3" />
            </Link>
          </CardContent>
        </Card>
      </div>

      {/* Main Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Recommended Next Activities */}
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base font-display flex items-center gap-2">
                <Compass className="h-4 w-4 text-primary" />
                Recommended Next Activities
              </CardTitle>
              <CardDescription>
                Adaptive sequence based on your mastery, prerequisites, and recent quizzes
              </CardDescription>
            </div>
            <Link href="/learning-path">
              <Button variant="ghost" size="sm">
                View Path
              </Button>
            </Link>
          </CardHeader>
          <CardContent>
            {recommended_activities.length === 0 ? (
              <div className="py-8 text-center text-sm text-muted-foreground">
                Create a subject, upload study materials, and take a quick quiz to generate your personalized learning path.
              </div>
            ) : (
              <div className="space-y-3">
                {recommended_activities.map((rec) => {
                  const targetHref =
                    rec.activity_type === 'ask_tutor' || rec.activity_type === 'learn_concept'
                      ? `/tutor?subjectId=${rec.subject_id}`
                      : `/assessments?subjectId=${rec.subject_id}`
                  return (
                    <div
                      key={rec.id || `${rec.concept_id}-${rec.activity_type}`}
                      className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-lg border border-border p-3.5 bg-background/50"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Badge variant="secondary" className="text-[11px] uppercase tracking-wide">
                            {rec.activity_type.replace('_', ' ')}
                          </Badge>
                          {rec.subject_name && (
                            <span className="text-xs text-muted-foreground">{rec.subject_name}</span>
                          )}
                        </div>
                        <p className="text-sm font-semibold text-foreground">{rec.title}</p>
                        <p className="text-xs text-muted-foreground">{rec.reason}</p>
                      </div>
                      <Link href={targetHref} className="shrink-0">
                        <Button size="sm" variant="outline">
                          Start <ArrowRight className="h-3.5 w-3.5 ml-1.5" />
                        </Button>
                      </Link>
                    </div>
                  )
                })}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Weak Concepts */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base font-display">Concepts Needing Focus</CardTitle>
            <CardDescription>Lowest mastery & prerequisite blockers</CardDescription>
          </CardHeader>
          <CardContent>
            {weak_concepts.length === 0 ? (
              <div className="py-8 text-center text-sm text-muted-foreground space-y-2">
                <CheckCircle2 className="h-6 w-6 text-emerald mx-auto" />
                <p>No weak concepts detected yet.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {weak_concepts.map((gap) => (
                  <div key={gap.concept_id} className="rounded-lg border border-border p-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">{gap.concept_name}</span>
                      <MasteryBadge level={gap.mastery_level} />
                    </div>
                    <Progress value={Math.round(gap.mastery_score * 100)} className="h-1.5" />
                    <p className="text-xs text-muted-foreground">{gap.reason}</p>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Subjects & Recent Assessments */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base font-display">My Subjects</CardTitle>
              <CardDescription>Progress across your enrolled study subjects</CardDescription>
            </div>
            <Link href="/subjects">
              <Button variant="ghost" size="sm">Manage</Button>
            </Link>
          </CardHeader>
          <CardContent>
            {subjects.length === 0 ? (
              <div className="py-6 text-center space-y-3">
                <p className="text-sm text-muted-foreground">No subjects created yet.</p>
                <Link href="/subjects">
                  <Button size="sm">Create Your First Subject</Button>
                </Link>
              </div>
            ) : (
              <div className="space-y-3">
                {subjects.map((sub) => (
                  <Link
                    key={sub.id}
                    href={`/subjects/${sub.id}`}
                    className="block rounded-lg border border-border p-3.5 hover:bg-muted/50 transition-colors"
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="font-medium text-sm">{sub.name}</span>
                      <span className="text-xs font-mono text-muted-foreground">
                        {sub.mastery_percent}% mastery
                      </span>
                    </div>
                    <Progress value={sub.mastery_percent} className="h-1.5 mb-2" />
                    <div className="text-xs text-muted-foreground">
                      {sub.material_count} material(s) · {sub.concept_count} concept(s)
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base font-display">Recent Assessment Performance</CardTitle>
              <CardDescription>Latest quiz results and accuracy</CardDescription>
            </div>
            <Link href="/assessments">
              <Button variant="ghost" size="sm">Take Quiz</Button>
            </Link>
          </CardHeader>
          <CardContent>
            {recent_assessments.length === 0 ? (
              <div className="py-6 text-center space-y-3">
                <p className="text-sm text-muted-foreground">No quizzes attempted yet.</p>
                <Link href="/assessments">
                  <Button size="sm" variant="outline">Generate a Quiz</Button>
                </Link>
              </div>
            ) : (
              <div className="space-y-2.5">
                {recent_assessments.map((att) => (
                  <div
                    key={att.id}
                    className="flex items-center justify-between rounded-lg border border-border p-3"
                  >
                    <div>
                      <p className="text-sm font-medium">{att.quiz_title}</p>
                      <p className="text-xs text-muted-foreground">
                        {att.subject_name} · {att.correct_count}/{att.total_questions} correct · {att.difficulty}
                      </p>
                    </div>
                    <Badge
                      variant="outline"
                      className="font-mono text-xs"
                    >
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
