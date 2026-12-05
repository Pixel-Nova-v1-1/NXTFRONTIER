'use client'

import { useState } from 'react'
import Link from 'next/link'
import { useQueryClient } from '@tanstack/react-query'
import { BookOpen, FileText, Network, Plus, Trash2 } from 'lucide-react'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { useCreateSubject, useDeleteSubject, useSubjects } from '@/lib/hooks/use-novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'

export default function SubjectsPage() {
  const queryClient = useQueryClient()
  const { data: subjects, isLoading } = useSubjects()
  const createSubject = useCreateSubject()
  const deleteSubject = useDeleteSubject()

  const [createOpen, setCreateOpen] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [examDate, setExamDate] = useState('')
  const [deleteId, setDeleteId] = useState<string | null>(null)

  const prefetchSubject = (subjectId: string) => {
    void queryClient.prefetchQuery({
      queryKey: QUERY_KEYS.subject(subjectId),
      queryFn: () => novaApi.getSubject(subjectId),
      staleTime: 60 * 1000,
    })
  }

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    await createSubject.mutateAsync({
      name: name.trim(),
      description: description.trim(),
      exam_date: examDate || null,
    })
    setName('')
    setDescription('')
    setExamDate('')
    setCreateOpen(false)
  }

  return (
    <div className="p-6 max-w-7xl mx-auto">
      <PageHeader
        title="My Subjects"
        description="Organize your courses, study materials, concepts, and mastery progress."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4 mr-2" />
            New Subject
          </Button>
        }
      />

      {isLoading ? (
        <div className="py-16 flex justify-center">
          <LoadingSpinner />
        </div>
      ) : !subjects || subjects.length === 0 ? (
        <Card className="p-10 text-center space-y-4">
          <BookOpen className="h-10 w-10 text-muted-foreground mx-auto" />
          <div>
            <h2 className="text-lg font-semibold font-display">No subjects yet</h2>
            <p className="text-sm text-muted-foreground mt-1">
              Create your first subject (for example, Calculus, Biology, or Algorithms) to upload notes and start learning.
            </p>
          </div>
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4 mr-2" />
            Create Subject
          </Button>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {subjects.map((sub) => (
            <Card key={sub.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <Link
                    href={`/subjects/${sub.id}`}
                    className="hover:underline"
                    onMouseEnter={() => prefetchSubject(sub.id)}
                    onFocus={() => prefetchSubject(sub.id)}
                  >
                    <CardTitle className="text-lg font-display">{sub.name}</CardTitle>
                  </Link>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 text-muted-foreground hover:text-destructive"
                    onClick={() => setDeleteId(sub.id)}
                    aria-label={`Delete ${sub.name}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
                <CardDescription className="line-clamp-2">
                  {sub.description || 'No description provided'}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div>
                  <div className="flex items-center justify-between text-xs mb-1.5">
                    <span className="text-muted-foreground">Subject Mastery</span>
                    <span className="font-mono font-semibold">{sub.mastery_percent}%</span>
                  </div>
                  <Progress value={sub.mastery_percent} className="h-2" />
                </div>
                <div className="flex items-center justify-between text-xs text-muted-foreground pt-1 border-t border-border">
                  <span className="inline-flex items-center gap-1">
                    <FileText className="h-3.5 w-3.5" />
                    {sub.material_count} material(s)
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Network className="h-3.5 w-3.5" />
                    {sub.concept_count} concept(s)
                  </span>
                </div>
                <Link
                  href={`/subjects/${sub.id}`}
                  className="block"
                  onMouseEnter={() => prefetchSubject(sub.id)}
                  onFocus={() => prefetchSubject(sub.id)}
                >
                  <Button variant="outline" size="sm" className="w-full">
                    Open Subject Workspace
                  </Button>
                </Link>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create Subject</DialogTitle>
            <DialogDescription>
              Add a course or topic area to group materials, concepts, and quizzes.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="subject-name">Subject Name</Label>
              <Input
                id="subject-name"
                placeholder="e.g., Linear Algebra"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="subject-desc">Description</Label>
              <Textarea
                id="subject-desc"
                placeholder="Syllabus focus, key modules, or study goal..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={3}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="exam-date">Target Exam Date (optional)</Label>
              <Input
                id="exam-date"
                type="date"
                value={examDate}
                onChange={(e) => setExamDate(e.target.value)}
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={createSubject.isPending || !name.trim()}>
                {createSubject.isPending ? 'Creating...' : 'Create Subject'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteId)}
        onOpenChange={(open) => !open && setDeleteId(null)}
        title="Delete subject?"
        description="This will permanently delete the subject, its concepts, quizzes, and uploaded materials."
        confirmText="Delete Subject"
        confirmVariant="destructive"
        isLoading={deleteSubject.isPending}
        onConfirm={async () => {
          if (deleteId) {
            await deleteSubject.mutateAsync(deleteId)
            setDeleteId(null)
          }
        }}
      />
    </div>
  )
}
