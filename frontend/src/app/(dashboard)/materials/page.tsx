'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import {
  BotMessageSquare,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileText,
  GitFork,
  RefreshCw,
  Trash2,
  Upload,
  XCircle,
} from 'lucide-react'
import {
  useDeleteMaterial,
  useMaterial,
  useMaterials,
  useSubjects,
} from '@/lib/hooks/use-novastudy'
import { novaApi } from '@/lib/api/novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { ProcessingStatus } from '@/components/common/ProcessingStatus'
import { LoadingState } from '@/components/common/LoadingState'
import { progressManager } from '@/services/progress/progressManager'
import { runTrackedOperation } from '@/services/progress/runTrackedOperation'
import { useOperationProgress, useOperationsList, useProgressUnmountCleanup } from '@/services/progress/useOperationProgress'
import { isTerminalLifecycle } from '@/services/progress/progressTypes'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { toast } from 'sonner'
import { formatApiError } from '@/lib/utils/error-handler'
import { useQueryClient } from '@tanstack/react-query'

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function MaterialsPage() {
  const qc = useQueryClient()
  const { data: subjects } = useSubjects()
  const [filterSubject, setFilterSubject] = useState<string>('all')
  const activeFilter = filterSubject === 'all' ? undefined : filterSubject
  const { data: materials, isLoading } = useMaterials(activeFilter)

  const [selectedSubject, setSelectedSubject] = useState<string>('')
  const [title, setTitle] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [selectedMaterialId, setSelectedMaterialId] = useState<string | null>(null)
  const [uploadOpIds, setUploadOpIds] = useState<string[]>([])
  const [reprocessOpId, setReprocessOpId] = useState<string | null>(null)
  const [reprocessingId, setReprocessingId] = useState<string | null>(null)
  const [openingId, setOpeningId] = useState<string | null>(null)
  const [lastUpload, setLastUpload] = useState<{ subjectId: string; title: string; file: File } | null>(null)
  const completedRef = useRef<Set<string>>(new Set())
  const streamUnsubsRef = useRef<Map<string, () => void>>(new Map())

  const uploadOps = useOperationsList(uploadOpIds)
  const reprocessOp = useOperationProgress(reprocessOpId)
  useProgressUnmountCleanup(uploadOpIds)

  useEffect(() => {
    for (const op of uploadOps) {
      if (op.lifecycle === 'completed' && !completedRef.current.has(op.operationId)) {
        completedRef.current.add(op.operationId)
        streamUnsubsRef.current.get(op.operationId)?.()
        streamUnsubsRef.current.delete(op.operationId)
        void qc.invalidateQueries({ queryKey: ['materials'] })
        void qc.invalidateQueries({ queryKey: ['subjects'] })
        void qc.invalidateQueries({ queryKey: ['dashboard'] })
        if (op.resultId) {
          void qc.invalidateQueries({ queryKey: ['material', op.resultId] })
        }
        toast.success(op.title ? `Completed: ${op.title}` : 'Document processing completed.')
      } else if (
        (op.lifecycle === 'failed' || op.lifecycle === 'cancelled') &&
        !completedRef.current.has(op.operationId)
      ) {
        completedRef.current.add(op.operationId)
        streamUnsubsRef.current.get(op.operationId)?.()
        streamUnsubsRef.current.delete(op.operationId)
      }
    }
  }, [uploadOps, qc])

  const deleteMutation = useDeleteMaterial()
  const { data: detail, isLoading: detailLoading } = useMaterial(selectedMaterialId)

  const startUploadRun = async (params: { subjectId: string; title: string; file: File }) => {
    setLastUpload(params)
    const { operationId, signal, runNonce } = progressManager.startOperation({
      operationType: 'document_upload',
      title: params.title || params.file.name,
      mode: 'determinate',
      percent: 2,
      stage: 'preparing',
      stageLabel: 'Preparing document',
      description: `Preparing ${params.file.name} (${formatBytes(params.file.size)})...`,
    })
    setUploadOpIds((prev) => [operationId, ...prev].slice(0, 5))

    const unsubscribe = progressManager.subscribeToBackendProgress(operationId, runNonce)
    streamUnsubsRef.current.set(operationId, unsubscribe)

    const fd = new FormData()
    fd.append('subject_id', params.subjectId)
    if (params.title) fd.append('title', params.title)
    fd.append('process_async', 'true')
    fd.append('operation_id', operationId)
    fd.append('file', params.file)

    try {
      const uploaded = await novaApi.uploadMaterial(
        fd,
        (uploadPct) => {
          const mapped = 5 + Math.round((uploadPct / 100) * 15)
          progressManager.updateOperation(
            operationId,
            {
              lifecycle: 'processing',
              mode: 'determinate',
              percent: mapped,
              stage: 'uploading',
              stageLabel: 'Uploading document',
              description:
                uploadPct < 100
                  ? `Uploading ${params.file.name} (${uploadPct}%)...`
                  : 'Upload transferred. Validating file on server...',
            },
            runNonce,
          )
        },
        { signal },
      )
      setTitle('')
      setFile(null)
      setSelectedMaterialId(uploaded.id)
      void qc.invalidateQueries({ queryKey: ['materials'] })

      if (uploaded.processing_status === 'completed') {
        progressManager.completeOperation(
          operationId,
          'Document ready',
          'Stored and indexed.',
          uploaded.id,
          runNonce,
        )
      }
    } catch (err) {
      unsubscribe()
      streamUnsubsRef.current.delete(operationId)
      if (signal.aborted) {
        progressManager.cancelOperation(operationId, 'Upload cancelled')
      } else {
        const msg = formatApiError(err)
        progressManager.failOperation(operationId, msg, 'Upload failed', runNonce)
        toast.error(msg)
      }
    }
  }

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault()
    const targetSubject = selectedSubject || subjects?.[0]?.id
    if (!targetSubject) {
      toast.error('Please create or select a subject first.')
      return
    }
    if (!file) {
      toast.error('Please choose a file to upload.')
      return
    }
    await startUploadRun({
      subjectId: targetSubject,
      title: title.trim(),
      file,
    })
  }

  const handleReprocess = async (id: string) => {
    setReprocessingId(id)
    const op = progressManager.startOperation({
      operationType: 'document_reprocess',
      title: 'Reprocessing study material',
      stageLabel: 'Re-extracting document text / OCR',
    })
    setReprocessOpId(op.operationId)
    progressManager.cleanupOperation(op.operationId, false)

    try {
      await runTrackedOperation(
        {
          operationId: op.operationId,
          operationType: 'document_reprocess',
          title: 'Reprocessing study material',
          stageLabel: 'Re-extracting document text / OCR',
        },
        ({ operationId, signal }) =>
          novaApi.reprocessMaterial(id, { operationId, signal }),
        {
          stageLabel: 'Reprocessing complete',
          description: 'Extracted content and embeddings updated.',
          getResultId: () => id,
        },
      )
      await qc.invalidateQueries({ queryKey: ['materials'] })
      await qc.invalidateQueries({ queryKey: ['material', id] })
      toast.success('Material reprocessed')
    } catch (err) {
      if (!formatApiError(err).toLowerCase().includes('cancel')) {
        toast.error(formatApiError(err))
      }
    } finally {
      setReprocessingId(null)
    }
  }

  const handleOpenOriginal = async (id: string) => {
    setOpeningId(id)
    try {
      const { signed_url } = await novaApi.getMaterialSignedUrl(id)
      window.open(signed_url, '_blank', 'noopener,noreferrer')
    } catch (err) {
      toast.error(formatApiError(err))
    } finally {
      setOpeningId(null)
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title="Study Materials"
        description="Upload PDFs, PowerPoint decks, Word docs, Markdown, text notes, or study images. Stored privately with page/slide citations."
      />

      {/* Upload Form */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base font-display flex items-center gap-2">
            <Upload className="h-4 w-4 text-primary" />
            Upload Study Material
          </CardTitle>
          <CardDescription>
            Supported formats: PDF, PPTX, DOCX, TXT, MD, PNG, JPG, WEBP, BMP
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form onSubmit={handleUpload} className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
            <div className="space-y-1.5">
              <Label>Subject</Label>
              <Select
                value={selectedSubject || subjects?.[0]?.id || ''}
                onValueChange={setSelectedSubject}
              >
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
              <Label>Title (optional)</Label>
              <Input
                placeholder="Defaults to filename"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Document File</Label>
              {file ? (
                <div className="flex h-9 items-center gap-2 rounded-md border border-input bg-popover px-3">
                  <span className="min-w-0 flex-1 truncate text-sm" title={file.name}>
                    {file.name}
                  </span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2"
                    onClick={() => setFile(null)}
                  >
                    Remove
                  </Button>
                </div>
              ) : (
                <Input
                  type="file"
                  accept=".pdf,.pptx,.docx,.txt,.md,.markdown,.png,.jpg,.jpeg,.webp,.bmp"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
              )}
            </div>
            <Button
              type="submit"
              disabled={!file || !subjects?.length}
            >
              Upload &amp; Process
            </Button>
          </form>

          {uploadOps.length > 0 && (
            <div className="space-y-2.5 pt-2">
              {uploadOps.map((op) => (
                <ProcessingStatus
                  key={op.operationId}
                  state={op}
                  onCancel={() => progressManager.cancelOperation(op.operationId)}
                  onRetry={
                    op.lifecycle === 'failed' && lastUpload
                      ? () => void startUploadRun(lastUpload)
                      : undefined
                  }
                  onDismiss={
                    isTerminalLifecycle(op.lifecycle)
                      ? () => setUploadOpIds((prev) => prev.filter((id) => id !== op.operationId))
                      : undefined
                  }
                />
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Library + Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader className="space-y-3">
            <div className="flex items-center justify-between">
              <CardTitle className="text-base font-display">Uploaded Library</CardTitle>
              <Select value={filterSubject} onValueChange={setFilterSubject}>
                <SelectTrigger className="w-40 h-8 text-xs">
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
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <LoadingState label="Loading study materials..." />
            ) : !materials || materials.length === 0 ? (
              <p className="text-sm text-muted-foreground py-8 text-center">
                No study materials uploaded yet.
              </p>
            ) : (
              <div className="space-y-2.5">
                {materials.map((mat) => {
                  const isSelected = mat.id === selectedMaterialId
                  return (
                    <div
                      key={mat.id}
                      onClick={() => setSelectedMaterialId(mat.id)}
                      className={`cursor-pointer rounded-lg border p-3 transition-colors ${
                        isSelected
                          ? 'border-primary bg-indigo-tint/40'
                          : 'border-border hover:bg-muted/50'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-sm font-medium truncate">{mat.title}</p>
                          <p className="text-xs text-muted-foreground truncate">
                            {mat.subject_name ? `${mat.subject_name} · ` : ''}
                            {mat.file_type.toUpperCase()} · {formatBytes(mat.file_size)} · {mat.page_count} page(s)
                          </p>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          {mat.processing_status === 'completed' && (
                            <CheckCircle2 className="h-4 w-4 text-emerald" />
                          )}
                          {(mat.processing_status === 'pending' ||
                            mat.processing_status === 'processing') && (
                            <Clock className="h-4 w-4 text-amber animate-pulse" />
                          )}
                          {mat.processing_status === 'failed' && (
                            <XCircle className="h-4 w-4 text-destructive" />
                          )}
                        </div>
                      </div>
                      {(mat.processing_error || mat.error_message) && (
                        <p className="text-[11px] text-amber mt-1.5 line-clamp-2">
                          {mat.processing_error || mat.error_message}
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader className="flex flex-row items-start justify-between gap-3 flex-wrap">
            <div>
              <CardTitle className="text-base font-display">
                {detail ? detail.title : 'Document Details & Preview'}
              </CardTitle>
              <CardDescription>
                {detail
                  ? `${detail.file_name} · ${formatBytes(detail.file_size)}${
                      detail.compressed_size ? ` (compressed copy: ${formatBytes(detail.compressed_size)})` : ''
                    } · ${detail.page_count} page/slide(s) · ${detail.chunk_count ?? 0} chunk(s)`
                  : 'Select a study material on the left to inspect extracted content and page references.'}
              </CardDescription>
            </div>
            {detail && (
              <div className="flex items-center gap-1.5 flex-wrap">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={openingId === detail.id}
                  onClick={() => handleOpenOriginal(detail.id)}
                >
                  <ExternalLink className="h-3.5 w-3.5 mr-1" />
                  {openingId === detail.id ? 'Opening...' : 'Open'}
                </Button>
                {detail.processing_status === 'completed' && (
                  <>
                    <Link href={`/tutor?subjectId=${detail.subject_id}&materialId=${detail.id}`}>
                      <Button variant="outline" size="sm">
                        <BotMessageSquare className="h-3.5 w-3.5 mr-1 text-primary" />
                        Study
                      </Button>
                    </Link>
                    <Link href={`/mind-map?subjectId=${detail.subject_id}&materialId=${detail.id}`}>
                      <Button variant="outline" size="sm">
                        <GitFork className="h-3.5 w-3.5 mr-1 text-primary" />
                        Mind Map
                      </Button>
                    </Link>
                  </>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  disabled={reprocessingId === detail.id}
                  onClick={() => handleReprocess(detail.id)}
                >
                  <RefreshCw className={`h-3.5 w-3.5 mr-1 ${reprocessingId === detail.id ? 'animate-spin' : ''}`} />
                  {detail.processing_status === 'failed' ? 'Retry' : 'Reprocess'}
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  className="text-muted-foreground hover:text-destructive"
                  onClick={async () => {
                    await deleteMutation.mutateAsync(detail.id)
                    setSelectedMaterialId(null)
                  }}
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
            )}
          </CardHeader>
          <CardContent>
            {reprocessOp && (
              <ProcessingStatus
                state={reprocessOp}
                compact
                className="mb-4"
                onCancel={() => progressManager.cancelOperation(reprocessOp.operationId)}
                onDismiss={
                  isTerminalLifecycle(reprocessOp.lifecycle)
                    ? () => setReprocessOpId(null)
                    : undefined
                }
              />
            )}
            {!selectedMaterialId ? (
              <div className="py-16 text-center text-sm text-muted-foreground">
                <FileText className="h-8 w-8 mx-auto mb-2 opacity-50" />
                Choose any material to view extracted text and indexed source references.
              </div>
            ) : detailLoading || !detail ? (
              <LoadingState label="Loading document details..." />
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap gap-2">
                  <Badge variant="outline">
                    Status: {detail.status || detail.processing_status}
                  </Badge>
                  <Badge variant="outline">Type: {detail.file_type.toUpperCase()}</Badge>
                  <Badge variant="outline">Size: {formatBytes(detail.file_size)}</Badge>
                  {detail.extraction_method && (
                    <Badge variant="secondary">Extractor: {detail.extraction_method}</Badge>
                  )}
                  {detail.subject_name && (
                    <Badge variant="outline">Subject: {detail.subject_name}</Badge>
                  )}
                </div>

                {(detail.processing_error || detail.error_message) && (
                  <div
                    className={`rounded-lg border p-3 text-xs ${
                      detail.processing_status === 'failed'
                        ? 'border-destructive/40 bg-destructive/10 text-destructive'
                        : 'border-amber/40 bg-amber/10 text-amber-900 dark:text-amber-200'
                    }`}
                  >
                    {detail.processing_error || detail.error_message}
                  </div>
                )}

                {detail.chunks && detail.chunks.length > 0 ? (
                  <div className="space-y-2.5 max-h-[520px] overflow-y-auto pr-1">
                    {detail.chunks.map((chunk) => (
                      <div
                        key={chunk.id}
                        className="rounded-lg border border-border p-3 bg-muted/30 space-y-1.5"
                      >
                        <div className="flex items-center justify-between text-xs text-muted-foreground font-mono">
                          <span>
                            {chunk.slide_number
                              ? `Slide ${chunk.slide_number}`
                              : chunk.page_number
                              ? `Page ${chunk.page_number}`
                              : `Chunk ${chunk.chunk_index + 1}`}
                            {chunk.section_title ? ` · ${chunk.section_title}` : ''}
                          </span>
                          <span>{chunk.token_count} tok</span>
                        </div>
                        <p className="text-xs leading-relaxed whitespace-pre-wrap text-foreground">
                          {chunk.content}
                        </p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    {detail.processing_error || 'No extracted chunks stored yet.'}
                  </p>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
