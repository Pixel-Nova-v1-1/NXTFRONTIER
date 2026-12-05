'use client'

import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, GraduationCap, Link2, Unplug } from 'lucide-react'
import { toast } from 'sonner'
import { PageHeader } from '@/components/common/PageHeader'
import { LoadingState } from '@/components/common/LoadingState'
import { ProcessingStatus } from '@/components/common/ProcessingStatus'
import { progressManager } from '@/services/progress/progressManager'
import { runTrackedOperation } from '@/services/progress/runTrackedOperation'
import { useOperationProgress } from '@/services/progress/useOperationProgress'
import { createOperationId, isTerminalLifecycle } from '@/services/progress/progressTypes'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { useSubjects } from '@/lib/hooks/use-novastudy'
import { formatApiError } from '@/lib/utils/error-handler'

export default function ClassroomPage() {
  const queryClient = useQueryClient()
  const { data: subjects } = useSubjects()
  const [courseId, setCourseId] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [importOpId, setImportOpId] = useState<string | null>(null)
  const importOp = useOperationProgress(importOpId)

  const statusQuery = useQuery({
    queryKey: ['classroom', 'status'],
    queryFn: novaApi.getClassroomStatus,
  })
  const coursesQuery = useQuery({
    queryKey: ['classroom', 'courses'],
    queryFn: novaApi.listClassroomCourses,
    enabled: Boolean(statusQuery.data?.connected),
  })
  const activeSubjectId = subjects?.some((subject) => subject.id === subjectId)
    ? subjectId
    : subjects?.[0]?.id || ''
  const activeCourseId = coursesQuery.data?.some((course) => course.id === courseId)
    ? courseId
    : coursesQuery.data?.[0]?.id || ''
  const courseworkQuery = useQuery({
    queryKey: ['classroom', 'coursework', activeCourseId, activeSubjectId],
    queryFn: () => novaApi.listClassroomCoursework(activeCourseId, activeSubjectId),
    enabled: Boolean(statusQuery.data?.connected && activeCourseId && activeSubjectId),
  })
  const connectMutation = useMutation({
    mutationFn: novaApi.startClassroomOAuth,
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
    onError: (error) => toast.error(formatApiError(error)),
  })
  const disconnectMutation = useMutation({
    mutationFn: novaApi.disconnectClassroom,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['classroom'] })
      setCourseId('')
      toast.success('Google Classroom disconnected')
    },
    onError: (error) => toast.error(formatApiError(error)),
  })
  const importMutation = useMutation({
    mutationFn: async (vars: {
      course_id: string
      coursework_id: string
      subject_id: string
      item_type?: 'assignment' | 'material'
    }) => {
      const opId = createOperationId('imp')
      setImportOpId(opId)
      return runTrackedOperation(
        {
          operationId: opId,
          operationType: 'classroom_import',
          title: 'Importing Google Classroom coursework',
          stageLabel: 'Checking Google Classroom item',
        },
        ({ operationId, signal }) =>
          novaApi.importClassroomCoursework(
            { ...vars, operation_id: operationId },
            { signal },
          ),
        { stageLabel: 'Coursework imported' },
      )
    },
    onSuccess: (material) => {
      queryClient.invalidateQueries({ queryKey: ['classroom', 'coursework'] })
      queryClient.invalidateQueries({ queryKey: ['materials'] })
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.subjects })
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      if (material.already_imported) {
        toast.success('This assignment is already imported')
      } else {
        const attached = material.imported_attachment_count
        toast.success(
          attached
            ? `Imported assignment and ${attached} attached Google Doc(s)/PDF(s)`
            : 'Imported assignment brief'
        )
      }
    },
    onError: (error) => {
      if (!formatApiError(error).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(error))
      }
    },
  })

  useEffect(() => {
    const result = new URLSearchParams(window.location.search).get('classroom')
    if (!result) return
    const messages: Record<string, string> = {
      connected: 'Google Classroom connected',
      denied: 'Google Classroom access was not granted',
      invalid_state: 'The Google sign-in expired. Please try again.',
      error: 'Could not connect Google Classroom. Check the OAuth setup and try again.',
    }
    if (result === 'connected') {
      queryClient.invalidateQueries({ queryKey: ['classroom'] })
      toast.success(messages[result])
    } else {
      toast.error(messages[result] || 'Google Classroom connection failed')
    }
    window.history.replaceState({}, '', '/classroom')
  }, [queryClient])

  const handleImport = (courseworkId: string, itemType?: 'assignment' | 'material') => {
    if (!activeCourseId || !activeSubjectId) return
    importMutation.mutate({
      course_id: activeCourseId,
      coursework_id: courseworkId,
      subject_id: activeSubjectId,
      item_type: itemType,
    })
  }

  if (statusQuery.isLoading || !statusQuery.data) {
    if (statusQuery.isError) {
      return (
        <div className="p-6 max-w-5xl mx-auto">
          <PageHeader title="Google Classroom" description="Connect your classes and coursework." />
          <p role="alert" className="mt-4 text-sm text-destructive">
            {formatApiError(statusQuery.error)}
          </p>
        </div>
      )
    }
    return (
      <div className="p-6 max-w-4xl mx-auto">
        <LoadingState label="Loading Google Classroom connection..." />
      </div>
    )
  }

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-6">
      <PageHeader
        title="Google Classroom"
        description="Browse your active classes and import assignment briefs into your study library."
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-base font-display flex items-center gap-2">
            <GraduationCap className="h-4 w-4 text-primary" />
            Google Account
          </CardTitle>
          <CardDescription>
            Nova Study reads your active courses and coursework. Google&apos;s Drive permission
            covers files in your Drive, but Nova Study only downloads Google Docs and PDFs attached
            to coursework you import. It never submits work or changes grades.
            {' '}Choose the Google account that has your Classroom courses when prompted; it can be
            different from your Nova Study login email.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {!statusQuery.data.configured ? (
            <div className="space-y-2 text-sm text-muted-foreground">
              <p>Google OAuth is not configured on the backend yet.</p>
              <p>
                Add a Google Classroom OAuth client ID and secret to the backend environment, then
                restart the API. Setup steps are in the README.
              </p>
            </div>
          ) : statusQuery.data.connected ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Badge variant="outline" className="text-emerald border-emerald/30">
                Account connected
              </Badge>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  onClick={() => connectMutation.mutate()}
                  disabled={connectMutation.isPending}
                >
                  {connectMutation.isPending
                    ? 'Opening Google...'
                    : 'Change Google account / update permissions'}
                </Button>
                <Button
                  variant="outline"
                  onClick={() => disconnectMutation.mutate()}
                  disabled={disconnectMutation.isPending}
                >
                  <Unplug className="h-4 w-4 mr-2" />
                  {disconnectMutation.isPending ? 'Disconnecting...' : 'Disconnect'}
                </Button>
              </div>
            </div>
          ) : (
            <Button
              onClick={() => connectMutation.mutate()}
              disabled={connectMutation.isPending}
            >
              {connectMutation.isPending ? 'Opening Google...' : 'Connect Google Classroom'}
            </Button>
          )}
        </CardContent>
      </Card>

      {statusQuery.data.connected && (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base font-display">Choose a class</CardTitle>
              <CardDescription>
                Select a subject to save imported assignments into, then choose a Classroom course.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <Select value={activeSubjectId} onValueChange={setSubjectId}>
                <SelectTrigger aria-label="Study subject">
                  <SelectValue placeholder="Choose a Nova Study subject" />
                </SelectTrigger>
                <SelectContent>
                  {(subjects || []).map((subject) => (
                    <SelectItem key={subject.id} value={subject.id}>
                      {subject.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={activeCourseId}
                onValueChange={setCourseId}
                disabled={coursesQuery.isLoading || !coursesQuery.data?.length}
              >
                <SelectTrigger aria-label="Google Classroom course">
                  <SelectValue placeholder="Choose a Classroom course" />
                </SelectTrigger>
                <SelectContent>
                  {(coursesQuery.data || []).map((course) => (
                    <SelectItem key={course.id} value={course.id}>
                      {course.name}{course.section ? ` · ${course.section}` : ''}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {!subjects?.length && (
                <p className="text-sm text-muted-foreground sm:col-span-2">
                  Create a subject first to import assignments.
                </p>
              )}
              {coursesQuery.isError && (
                <p role="alert" className="text-sm text-destructive sm:col-span-2">
                  {formatApiError(coursesQuery.error)}
                </p>
              )}
              {!coursesQuery.isLoading && coursesQuery.data?.length === 0 && (
                <p className="text-sm text-muted-foreground sm:col-span-2">
                  No active Google Classroom courses were found.
                </p>
              )}
            </CardContent>
          </Card>

          {activeCourseId && activeSubjectId && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base font-display">Coursework &amp; Notes</CardTitle>
                <CardDescription>
                  Imports include assignments, class notes/materials, and attached Google Docs/PDFs. Other
                  attachment types remain links in the brief.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {importOp && (
                  <div className="mb-4">
                    <ProcessingStatus
                      state={importOp}
                      compact
                      onCancel={() => progressManager.cancelOperation(importOp.operationId)}
                      onDismiss={
                        isTerminalLifecycle(importOp.lifecycle)
                          ? () => setImportOpId(null)
                          : undefined
                      }
                    />
                  </div>
                )}
                {courseworkQuery.isLoading ? (
                  <LoadingState label="Loading coursework..." />
                ) : courseworkQuery.isError ? (
                  <p role="alert" className="text-sm text-destructive">
                    {formatApiError(courseworkQuery.error)}
                  </p>
                ) : !courseworkQuery.data?.length ? (
                  <p className="text-sm text-muted-foreground py-4">
                    No published coursework was found for this course.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {courseworkQuery.data.map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-col gap-3 rounded-lg border border-border p-4 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="font-medium">{item.title}</h3>
                            <Badge variant="secondary">
                              {item.item_type === 'material' ? 'Note / Material' : 'Assignment'}
                            </Badge>
                            {item.state && <Badge variant="outline">{item.state.toLowerCase()}</Badge>}
                          </div>
                          {item.description && (
                            <p className="text-sm text-muted-foreground line-clamp-2">
                              {item.description}
                            </p>
                          )}
                          <p className="text-xs text-muted-foreground flex items-center gap-1">
                            <Link2 className="h-3 w-3" />
                            {item.materials.length} attached resource(s)
                          </p>
                        </div>
                        <div className="flex shrink-0 gap-2">
                          {item.alternate_link && (
                            <Button variant="outline" size="sm" asChild>
                              <a href={item.alternate_link} target="_blank" rel="noreferrer">
                                <ExternalLink className="h-3.5 w-3.5 mr-1.5" />
                                Open
                              </a>
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant={item.already_imported ? 'outline' : 'default'}
                            disabled={item.already_imported || importMutation.isPending}
                            onClick={() => handleImport(item.id, item.item_type)}
                          >
                            {item.already_imported ? 'Imported' : 'Import'}
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
