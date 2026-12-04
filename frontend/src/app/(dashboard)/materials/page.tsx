'use client'

import { useState } from 'react'
import Link from 'next/link'
import {
  CheckCircle2,
  Clock,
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
  useUploadMaterial,
} from '@/lib/hooks/use-novastudy'
import { novaApi } from '@/lib/api/novastudy'
import { PageHeader } from '@/components/common/PageHeader'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'
import { toast } from 'sonner'
import { formatApiError } from '@/lib/utils/error-handler'
import { useQueryClient } from '@tanstack/react-query'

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

  const uploadMutation = useUploadMaterial()
  const deleteMutation = useDeleteMaterial()
  const { data: detail, isLoading: detailLoading } = useMaterial(selectedMaterialId)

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
    const fd = new FormData()
    fd.append('subject_id', targetSubject)
    if (title.trim()) fd.append('title', title.trim())
    fd.append('process_async', 'false')
    fd.append('file', file)

    const uploaded = await uploadMutation.mutateAsync(fd)
    setTitle('')
    setFile(null)
    setSelectedMaterialId(uploaded.id)
  }

  const handleReprocess = async (id: string) => {
    try {
      await novaApi.reprocessMaterial(id)
      qc.invalidateQueries({ queryKey: ['materials'] })
      qc.invalidateQueries({ queryKey: ['material', id] })
      toast.success('Material reprocessed')
    } catch (err) {
      toast.error(formatApiError(err))
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <PageHeader
        title="Study Materials"
        description="Upload PDFs, PowerPoint decks, Word docs, Markdown, text notes, or study images. Page and slide numbers are preserved for citations."
      />

      {/* Upload Form */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base font-display flex items-center gap-2">
            <Upload className="h-4 w-4 text-primary" />
            Upload Study Material
          </CardTitle>
          <CardDescription>
            Supported formats: PDF, PPTX, DOCX, TXT, MD, PNG, JPG, WEBP
          </CardDescription>
        </CardHeader>
        <CardContent>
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
              <Input
                type="file"
                accept=".pdf,.pptx,.ppt,.docx,.txt,.md,.markdown,.png,.jpg,.jpeg,.webp,.bmp"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
              />
            </div>
            <Button
              type="submit"
              disabled={uploadMutation.isPending || !file || !subjects?.length}
            >
              {uploadMutation.isPending ? 'Extracting & Indexing...' : 'Upload & Process'}
            </Button>
          </form>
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
              <div className="py-8 flex justify-center">
                <LoadingSpinner />
              </div>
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
                            {mat.subject_name} · {mat.file_type.toUpperCase()} · {mat.page_count} page(s)
                          </p>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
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
                      {mat.processing_error && (
                        <p className="text-[11px] text-amber mt-1.5 line-clamp-2">
                          {mat.processing_error}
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
          <CardHeader className="flex flex-row items-start justify-between gap-3">
            <div>
              <CardTitle className="text-base font-display">
                {detail ? detail.title : 'Document Details & Preview'}
              </CardTitle>
              <CardDescription>
                {detail
                  ? `${detail.file_name} · ${detail.page_count} page/slide(s) · ${detail.chunk_count ?? 0} indexed chunk(s)`
                  : 'Select a study material on the left to inspect extracted content and page references.'}
              </CardDescription>
            </div>
            {detail && (
              <div className="flex items-center gap-1.5">
                {detail.processing_status === 'completed' && (
                  <Link href={`/mind-map?subjectId=${detail.subject_id}&materialId=${detail.id}`}>
                    <Button variant="outline" size="sm">
                      <GitFork className="h-3.5 w-3.5 mr-1 text-primary" />
                      Mind Map
                    </Button>
                  </Link>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => handleReprocess(detail.id)}
                >
                  <RefreshCw className="h-3.5 w-3.5 mr-1" />
                  Reprocess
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
            {!selectedMaterialId ? (
              <div className="py-16 text-center text-sm text-muted-foreground">
                <FileText className="h-8 w-8 mx-auto mb-2 opacity-50" />
                Choose any material to view extracted text and indexed source references.
              </div>
            ) : detailLoading || !detail ? (
              <div className="py-12 flex justify-center">
                <LoadingSpinner />
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap gap-2">
                  <Badge variant="outline">Status: {detail.processing_status}</Badge>
                  <Badge variant="outline">Type: {detail.file_type.toUpperCase()}</Badge>
                  <Badge variant="outline">Subject: {detail.subject_name}</Badge>
                </div>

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
