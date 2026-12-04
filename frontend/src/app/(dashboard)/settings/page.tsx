'use client'

import { useEffect, useState } from 'react'
import { CheckCircle2, Sparkles, User, XCircle } from 'lucide-react'
import { useSettings, useUpdateSettings } from '@/lib/hooks/use-novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { LoadingState } from '@/components/common/LoadingState'

export default function SettingsPage() {
  const { data, isLoading } = useSettings()
  const updateSettings = useUpdateSettings()

  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [studyGoal, setStudyGoal] = useState('')
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium')
  const [dailyMinutes, setDailyMinutes] = useState<number>(30)

  useEffect(() => {
    if (data?.profile) {
      setName(data.profile.name || '')
      setEmail(data.profile.email || '')
      setStudyGoal(data.profile.study_goal || '')
      setDifficulty(data.profile.preferred_difficulty || 'medium')
      setDailyMinutes(data.profile.daily_target_minutes || 30)
    }
  }, [data])

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    await updateSettings.mutateAsync({
      name: name.trim(),
      email: email.trim() || null,
      study_goal: studyGoal.trim(),
      preferred_difficulty: difficulty,
      daily_target_minutes: Number(dailyMinutes) || 30,
    })
  }

  if (isLoading || !data) {
    return (
      <div className="p-6 max-w-4xl mx-auto">
        <LoadingState
          label="Loading account settings..."
          description="Checking student preferences and AI provider status."
        />
      </div>
    )
  }

  return (
    <div className="p-6 max-w-4xl mx-auto space-y-6">
      <PageHeader
        title="Settings"
        description="Manage your student learning profile and view backend AI readiness."
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-base font-display flex items-center gap-2">
            <User className="h-4 w-4 text-primary" />
            Student Profile & Preferences
          </CardTitle>
          <CardDescription>
            Personalize your study goal and default assessment difficulty.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="student-name">Name</Label>
                <Input
                  id="student-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="student-email">Email (optional)</Label>
                <Input
                  id="student-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="study-goal">Learning Goal</Label>
              <Textarea
                id="study-goal"
                value={studyGoal}
                onChange={(e) => setStudyGoal(e.target.value)}
                rows={2}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label>Preferred Quiz Difficulty</Label>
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
                <Label htmlFor="daily-minutes">Daily Study Target (minutes)</Label>
                <Input
                  id="daily-minutes"
                  type="number"
                  min={5}
                  max={600}
                  value={dailyMinutes}
                  onChange={(e) => setDailyMinutes(Number(e.target.value))}
                />
              </div>
            </div>

            <Button type="submit" disabled={updateSettings.isPending}>
              {updateSettings.isPending ? 'Saving...' : 'Save Preferences'}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base font-display flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-teal" />
            Multi-Provider AI Intelligence Status
          </CardTitle>
          <CardDescription>
            API keys remain strictly on the backend (.env) and are never exposed to the browser.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="flex items-center justify-between border-b border-border pb-2">
            <span className="text-muted-foreground">Active Router</span>
            <span className="font-medium">{data.ai.provider}</span>
          </div>
          <div className="flex items-center justify-between border-b border-border pb-2">
            <span className="text-muted-foreground">Provider Readiness</span>
            {data.ai.configured ? (
              <Badge variant="outline" className="text-emerald border-emerald/30 bg-emerald-tint/30 gap-1">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {data.ai.configured_providers?.length || 1} Provider(s) Ready
              </Badge>
            ) : (
              <Badge variant="outline" className="text-amber border-amber/30 bg-amber-tint/30 gap-1">
                <XCircle className="h-3.5 w-3.5" />
                No Backend Keys Configured
              </Badge>
            )}
          </div>
          {data.ai.providers && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 pb-2 border-b border-border">
              {Object.entries(data.ai.providers).map(([prov, info]) => (
                <div key={prov} className="rounded-md border border-border p-2.5 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium uppercase text-xs tracking-wide">{prov}</span>
                    <Badge variant="outline" className="text-[11px]">
                      {info.available ? 'Ready' : info.configured ? 'Cooldown' : 'Unset'}
                    </Badge>
                  </div>
                  <div className="font-mono text-[11px] text-muted-foreground truncate">
                    {info.default_model}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="flex items-center justify-between border-b border-border pb-2">
            <span className="text-muted-foreground">Primary RAG & Tutor Route</span>
            <code className="font-mono text-xs bg-muted px-2 py-0.5 rounded">{data.ai.model}</code>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-muted-foreground">Embedding Route</span>
            <code className="font-mono text-xs bg-muted px-2 py-0.5 rounded">
              {data.ai.embedding_model}
            </code>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
