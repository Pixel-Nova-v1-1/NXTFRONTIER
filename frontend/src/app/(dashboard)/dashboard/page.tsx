'use client'

import { useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import { useDashboard, useMaterials } from '@/lib/hooks/use-novastudy'
import { useAuth } from '@/lib/hooks/use-auth'
import { MasteryBadge } from '@/components/common/PageHeader'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { LoadingState } from '@/components/common/LoadingState'
import { buildYoutubeRecommendations } from '@/lib/utils/youtube-recommendations'
import { DashboardTour } from '@/components/onboarding/DashboardTour'
import { novaApi } from '@/lib/api/novastudy'
import { formatApiError } from '@/lib/utils/error-handler'

const STUDIO_TOOLS = [
  {
    title: 'AI Tutor',
    subtitle: 'Source-cited Q&A',
    href: '/tutor',
    icon: (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="shrink-0 text-purple-400"
        aria-hidden="true"
      >
        <path d="M11.017 2.814a1 1 0 0 1 1.966 0l1.051 5.558a2 2 0 0 0 1.594 1.594l5.558 1.051a1 1 0 0 1 0 1.966l-5.558 1.051a2 2 0 0 0-1.594 1.594l-1.051 5.558a1 1 0 0 1-1.966 0l-1.051-5.558a2 2 0 0 0-1.594-1.594l-5.558-1.051a1 1 0 0 1 0-1.966l5.558-1.051a2 2 0 0 0 1.594-1.594z" />
      </svg>
    ),
  },
  {
    title: 'Mind Maps',
    subtitle: 'Concept trees',
    href: '/mind-map',
    icon: (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="shrink-0 text-teal-400"
        aria-hidden="true"
      >
        <path d="M8 12h.5a3.5 3.5 0 0 1 3.5 3.5 3.5 3.5 0 0 0 3.5 3.5h.5" />
        <path d="M8.5 12A3.5 3.5 0 0 0 12 8.5 3.5 3.5 0 0 1 15.5 5h.5" />
        <rect x="16" y="16" width="6" height="6" rx="1" />
        <rect x="16" y="2" width="6" height="6" rx="1" />
        <rect x="2" y="9" width="6" height="6" rx="1" />
      </svg>
    ),
  },
  {
    title: 'Knowledge Map',
    subtitle: 'Mastery and gaps',
    href: '/knowledge-map',
    icon: (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="shrink-0 text-sky-400"
        aria-hidden="true"
      >
        <path d="M12 18V5" />
        <path d="M15 13a4.17 4.17 0 0 1-3-4 4.17 4.17 0 0 1-3 4" />
        <path d="M17.707 6.294A3 3 0 1 0 12 5a3 3 0 1 0-5.707 1.294" />
        <path d="M17.996 5.125a4 4 0 0 1 2.526 5.77" />
        <path d="M18 18a4 4 0 0 0 2-7.465" />
        <path d="M19.967 17.482a4 4 0 1 1-7.967.517 4 4 0 1 1-7.967-.517" />
        <path d="M6 18a4 4 0 0 1-2-7.465" />
        <path d="M6.004 5.125a4 4 0 0 0-2.526 5.77" />
      </svg>
    ),
  },
  {
    title: 'Assessments',
    subtitle: 'Practice quizzes',
    href: '/assessments',
    icon: (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="shrink-0 text-emerald-400"
        aria-hidden="true"
      >
        <path d="M8 2v4" />
        <path d="M12 2v4" />
        <path d="M16 2v4" />
        <rect width="16" height="18" x="4" y="4" rx="2" />
        <path d="M8 10h6" />
        <path d="M8 14h8" />
        <path d="M8 18h5" />
      </svg>
    ),
  },
  {
    title: 'Learning Path',
    subtitle: 'Study sequence',
    href: '/learning-path',
    icon: (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="shrink-0 text-amber-400"
        aria-hidden="true"
      >
        <path d="M9 5h8.5a1 1 0 0 1 0 7h-11a1 1 0 0 0 0 7H15" />
        <circle cx="18" cy="19" r="3" />
        <circle cx="6" cy="5" r="3" />
      </svg>
    ),
  },
  {
    title: 'Classroom',
    subtitle: 'Coursework import',
    href: '/classroom',
    icon: (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        className="shrink-0 text-violet-400"
        aria-hidden="true"
      >
        <path
          d="M3 5v14a1 1 45 0 0 1 1h16a1 1 135 0 0 1-1V5a1 1 45 0 0-1-1H4a1 1 135 0 0-1 1Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="butt"
          strokeLinejoin="miter"
          strokeMiterlimit="4"
        />
        <path d="M14 18h4v2h-4z" fill="currentColor" />
        <path
          d="M12 12a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm0 .75c-1.001 0-3 .502-3 1.5V15h6v-.75c0-.998-1.999-1.5-3-1.5z"
          fill="currentColor"
        />
        <path
          d="M15.75 10.5a1.125 1.125 0 1 0 0 2.25 1.125 1.125 0 0 0 0-2.25zm0 2.813c-.17 0-.38.02-.602.058.203.235.352.537.352.879V15H18v-.563c0-.748-1.5-1.124-2.25-1.124zm-1.73.435c-.307.176-.52.407-.52.69v.062h1v-.25c0-.082-.032-.162-.168-.287a1.68 1.68 0 0 0-.312-.215zM8.25 10.5a1.125 1.125 0 1 0 0 2.25 1.125 1.125 0 0 0 0-2.25zm0 2.813c-.75 0-2.25.376-2.25 1.124V15h2.5v-.75c0-.342.15-.644.352-.879a3.603 3.603 0 0 0-.602-.059zm1.73.435a1.68 1.68 0 0 0-.312.215c-.136.125-.168.205-.168.287v.25h1v-.063c0-.282-.213-.513-.52-.689z"
          fill="currentColor"
        />
      </svg>
    ),
  },
]

export default function DashboardPage() {
  const router = useRouter()
  const { user } = useAuth()
  const [selectedSubjectId, setSelectedSubjectId] = useState<string | undefined>(undefined)
  const [promptInput, setPromptInput] = useState('')

  const { data, isLoading, error } = useDashboard()
  const { data: materials = [], isLoading: materialsLoading } = useMaterials(selectedSubjectId)
  const videoMaterials = materials.slice(0, 4)
  const videoMaterialIds = videoMaterials.map((material) => material.id)
  const {
    data: detailedVideoMaterials = [],
    isLoading: videoMaterialsLoading,
    error: videoMaterialsError,
  } = useQuery({
    queryKey: ['youtube', 'material-details', videoMaterialIds],
    queryFn: () => Promise.all(videoMaterials.map((material) => novaApi.getMaterial(material.id))),
    enabled: Boolean(!materialsLoading && videoMaterialIds.length),
    staleTime: 30 * 60 * 1000,
  })
  const {
    data: mindMapSummaries = [],
    isLoading: mindMapsLoading,
    error: mindMapsError,
  } = useQuery({
    queryKey: ['mind-maps', 'youtube', selectedSubjectId, videoMaterialIds],
    queryFn: () => novaApi.listMindMaps(selectedSubjectId),
    enabled: Boolean(!materialsLoading && videoMaterialIds.length),
    staleTime: 30 * 60 * 1000,
  })
  const videoMaterialIdSet = new Set(videoMaterialIds)
  const videoSubjectIdSet = new Set(videoMaterials.map((material) => material.subject_id))
  const mindMapsByMaterial = new Map<string, string>()
  const mindMapsBySubject = new Map<string, string>()
  for (const mindMap of mindMapSummaries) {
    if (
      mindMap.material_id &&
      videoMaterialIdSet.has(mindMap.material_id) &&
      !mindMapsByMaterial.has(mindMap.material_id)
    ) {
      mindMapsByMaterial.set(mindMap.material_id, mindMap.id)
    } else if (
      !mindMap.material_id &&
      mindMap.subject_id &&
      videoSubjectIdSet.has(mindMap.subject_id) &&
      !mindMapsBySubject.has(mindMap.subject_id)
    ) {
      mindMapsBySubject.set(mindMap.subject_id, mindMap.id)
    }
  }
  const mindMapIds = [...new Set([...mindMapsByMaterial.values(), ...mindMapsBySubject.values()])]
  const topicExtractionSubjectIds = [
    ...new Set(
      videoMaterials
        .filter(
          (material) =>
            !mindMapsByMaterial.has(material.id) &&
            !mindMapsBySubject.has(material.subject_id),
        )
        .map((material) => material.subject_id),
    ),
  ]
  const {
    data: videoMindMaps = [],
    isLoading: videoMindMapsLoading,
    error: videoMindMapsError,
  } = useQuery({
    queryKey: ['youtube', 'mind-map-details', mindMapIds],
    queryFn: () => Promise.all(mindMapIds.map((id) => novaApi.getMindMap(id))),
    enabled: Boolean(!mindMapsLoading && mindMapIds.length),
    staleTime: 30 * 60 * 1000,
  })
  const {
    data: extractedTopicMaps = [],
    isLoading: topicExtractionLoading,
    error: topicExtractionError,
  } = useQuery({
    queryKey: [
      'youtube',
      'mind-map-topic-extraction',
      topicExtractionSubjectIds,
      videoMaterialIds,
    ],
    queryFn: ({ signal }) =>
      Promise.all(
        topicExtractionSubjectIds.map((subjectId) =>
          novaApi.extractMindMapTopics({ subject_id: subjectId }, { signal }),
        ),
      ),
    enabled: Boolean(
      !videoMaterialsLoading &&
        !videoMaterialsError &&
        !mindMapsLoading &&
        topicExtractionSubjectIds.length,
    ),
    staleTime: 30 * 60 * 1000,
    retry: false,
  })
  const videoRecommendations = buildYoutubeRecommendations(
    detailedVideoMaterials,
    data?.subjects ?? [],
    [...videoMindMaps, ...extractedTopicMaps],
  )
  const youtubeQueries = videoRecommendations.map((recommendation) => recommendation.query)
  const {
    data: youtubeResults,
    isLoading: youtubeLoading,
    error: youtubeError,
  } = useQuery({
    queryKey: ['youtube', 'recommendations', youtubeQueries],
    queryFn: () => novaApi.searchYoutubeVideos(youtubeQueries),
    enabled: Boolean(
      data &&
        youtubeQueries.length &&
        !materialsLoading &&
        !videoMaterialsLoading &&
        !mindMapsLoading &&
        !videoMindMapsLoading &&
        !topicExtractionLoading &&
        !videoMaterialsError &&
        !mindMapsError &&
        !videoMindMapsError &&
        !topicExtractionError,
    ),
    staleTime: 30 * 60 * 1000,
  })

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
        <div className="rounded-2xl border border-border bg-card p-6 text-center">
          <p className="text-sm text-destructive">Failed to load dashboard overview.</p>
        </div>
      </div>
    )
  }

  const { student, overview, subjects, weak_concepts, recommended_activities, recent_assessments } =
    data

  const handleAskTutor = (text?: string) => {
    const query = (text ?? promptInput).trim()
    if (query) {
      router.push(`/tutor?q=${encodeURIComponent(query)}`)
    } else {
      router.push('/tutor')
    }
  }

  return (
    <div className="mx-auto flex h-full max-w-[1440px] flex-col gap-5 p-4 sm:p-6">
      <DashboardTour userKey={user?.email || user?.id || student.name} ready={true} />
      {/* Top Notebook Header */}
      <div className="flex flex-col gap-4 border-b border-border pb-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="font-display text-2xl sm:text-3xl tracking-tight text-foreground">
            Welcome back, {student.name}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {subjects.length > 0
              ? `${subjects.length} subject${subjects.length === 1 ? '' : 's'} · ${materials.length} source${materials.length === 1 ? '' : 's'}`
              : 'Your study notebook'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link href="/materials">
            <Button variant="outline" size="sm" className="rounded-full">
              Add Source
            </Button>
          </Link>
          <Link href="/classroom" data-tour="classroom">
            <Button variant="outline" size="sm" className="rounded-full">
              Classroom
            </Button>
          </Link>
          <Link href="/tutor">
            <Button size="sm" className="rounded-full">
              Open AI Tutor
            </Button>
          </Link>
        </div>
      </div>

      {/* Subject Filter Pills */}
      {subjects.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setSelectedSubjectId(undefined)}
            className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors border ${
              !selectedSubjectId
                ? 'bg-primary text-primary-foreground border-primary'
                : 'bg-card text-muted-foreground border-border hover:text-foreground'
            }`}
          >
            All Subjects ({subjects.length})
          </button>
          {subjects.map((sub) => (
            <button
              key={sub.id}
              type="button"
              onClick={() => setSelectedSubjectId(sub.id)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors border ${
                selectedSubjectId === sub.id
                  ? 'bg-primary text-primary-foreground border-primary'
                  : 'bg-card text-muted-foreground border-border hover:text-foreground'
              }`}
            >
              {sub.name}
            </button>
          ))}
        </div>
      )}

      {/* 3-Panel Notebook Workspace */}
      <div className="grid flex-1 grid-cols-1 gap-5 lg:grid-cols-12">
        {/* LEFT PANEL: Sources */}
        <section data-tour="sources" className="flex flex-col rounded-2xl border border-border bg-card lg:col-span-3">
          <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-foreground">Sources</h2>
              <span className="font-mono text-xs text-muted-foreground">{materials.length}</span>
            </div>
            <Link
              href="/materials"
              className="rounded-full border border-border px-2.5 py-1 text-[11px] font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              Add
            </Link>
          </div>

          <div className="flex-1 space-y-2 overflow-y-auto p-3 max-h-[540px]">
            {materialsLoading ? (
              <LoadingState inline className="w-full justify-center py-8" label="Loading sources..." />
            ) : materials.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border px-4 py-10 text-center">
                <p className="text-xs font-medium text-foreground">No sources added</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Upload PDF, DOCX, PPTX, or import from Classroom.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  <Link href="/materials">
                    <Button size="sm" variant="outline" className="h-7 rounded-full text-xs">
                      Upload
                    </Button>
                  </Link>
                  <Link href="/classroom" data-tour="classroom">
                    <Button size="sm" variant="ghost" className="h-7 rounded-full text-xs">
                      Classroom
                    </Button>
                  </Link>
                </div>
              </div>
            ) : (
              materials.slice(0, 12).map((mat) => (
                <Link
                  key={mat.id}
                  href={`/materials?id=${mat.id}`}
                  className="flex items-start justify-between gap-2.5 rounded-xl border border-transparent bg-muted/40 p-2.5 transition-colors hover:border-border hover:bg-muted/70"
                >
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium text-foreground">
                      {mat.title || mat.file_name}
                    </p>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      {(mat.file_type || 'file').toUpperCase()} · {mat.chunk_count ?? 0} chunks
                    </p>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      mat.processing_status === 'completed'
                        ? 'bg-emerald-500/15 text-emerald-400'
                        : 'bg-amber-500/15 text-amber-400'
                    }`}
                  >
                    {mat.processing_status === 'completed' ? 'Ready' : mat.processing_status}
                  </span>
                </Link>
              ))
            )}
          </div>

          <div className="border-t border-border p-3">
            <Link
              href="/subjects"
              className="flex items-center justify-between rounded-xl px-2.5 py-2 text-xs text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
            >
              <span>Subjects</span>
              <span className="font-mono">{subjects.length}</span>
            </Link>
          </div>
        </section>

        {/* CENTER PANEL: Overview + Ask Tutor */}
        <section data-tour="next-steps" className="flex flex-col justify-between gap-4 rounded-2xl border border-border bg-card p-5 lg:col-span-5">
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-border bg-muted/30 p-3">
                <p className="text-[11px] text-muted-foreground">Mastery</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {overview.average_mastery_percent}%
                </p>
                <Progress value={overview.average_mastery_percent} className="mt-1.5 h-1" />
              </div>

              <div className="rounded-xl border border-border bg-muted/30 p-3">
                <p className="text-[11px] text-muted-foreground">Subjects</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {overview.subject_count}
                </p>
                <p className="mt-1 text-[10px] text-muted-foreground">
                  {overview.tracked_concepts} concepts
                </p>
              </div>

              <div className="rounded-xl border border-border bg-muted/30 p-3">
                <p className="text-[11px] text-muted-foreground">Quiz Avg</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {overview.average_assessment_score}%
                </p>
                <p className="mt-1 text-[10px] text-muted-foreground">
                  {overview.total_assessments} attempt(s)
                </p>
              </div>

              <div className="rounded-xl border border-border bg-muted/30 p-3">
                <p className="text-[11px] text-muted-foreground">Gaps</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {weak_concepts.length}
                </p>
                <Link
                  href="/knowledge-map"
                  className="mt-1 inline-block text-[10px] text-muted-foreground hover:text-foreground"
                >
                  View map
                </Link>
              </div>
            </div>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-foreground">Next Steps</h2>
                <Link
                  href="/learning-path"
                  className="text-xs text-muted-foreground hover:text-foreground"
                >
                  Learning path
                </Link>
              </div>

              {recommended_activities.length === 0 ? (
                <div className="rounded-xl border border-border bg-muted/20 p-4 text-xs text-muted-foreground">
                  Add a subject and upload notes to populate your study queue.
                </div>
              ) : (
                <div className="space-y-2">
                  {recommended_activities.slice(0, 3).map((act, idx) => (
                    <Link
                      key={act.id || idx}
                      href={
                        act.activity_type === 'take_quiz' || act.activity_type === 'practice_weak'
                          ? `/assessments?subject=${act.subject_id}`
                          : `/tutor?subject=${act.subject_id}`
                      }
                      className="flex items-center justify-between gap-3 rounded-xl border border-border bg-muted/25 px-3.5 py-2.5 transition-colors hover:bg-muted/60"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-xs font-medium text-foreground">{act.title}</p>
                        <p className="truncate text-[11px] text-muted-foreground">{act.reason}</p>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <h3 className="text-xs font-medium text-muted-foreground">Focus Areas</h3>
              {weak_concepts.length === 0 ? (
                <div className="rounded-xl border border-border bg-muted/20 px-3.5 py-2.5 text-xs text-muted-foreground">
                  No weak concepts flagged.
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {weak_concepts.slice(0, 5).map((wc) => (
                    <Link
                      key={wc.concept_id}
                      href={`/tutor?concept=${encodeURIComponent(wc.concept_name)}`}
                      className="inline-flex items-center gap-2 rounded-full border border-border bg-muted/30 px-3 py-1 text-xs hover:bg-muted/60"
                    >
                      <span className="font-medium text-foreground">{wc.concept_name}</span>
                      <MasteryBadge level={wc.mastery_level} />
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>

          <Link
            href="/tutor"
            data-tour="ai-tutor"
            className="flex w-full items-center justify-center gap-2 rounded-full bg-primary px-4 py-2.5 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            Go to AI Tutor
          </Link>
        </section>

        {/* RIGHT PANEL: Studio */}
        <section data-tour="studio" className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4 lg:col-span-4">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h2 className="text-sm font-semibold text-foreground">Studio</h2>
            <Link
              href="/history"
              className="text-[11px] text-muted-foreground hover:text-foreground"
            >
              History
            </Link>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            {STUDIO_TOOLS.map((tool) => (
              <Link
                key={tool.href}
                href={tool.href}
                className="flex items-center gap-3 rounded-xl border border-border bg-muted/25 p-3.5 transition-colors hover:border-purple-400/40 hover:bg-muted/60"
              >
                {tool.icon}
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-foreground">{tool.title}</p>
                  <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{tool.subtitle}</p>
                </div>
              </Link>
            ))}
          </div>

          <div className="mt-auto space-y-2.5 border-t border-border pt-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold text-foreground">Recent Assessments</h3>
              <Link
                href="/assessments"
                className="text-[11px] text-muted-foreground hover:text-foreground"
              >
                Open quizzes
              </Link>
            </div>

            {recent_assessments.length === 0 ? (
              <p className="rounded-xl border border-border bg-muted/20 px-3 py-2.5 text-xs text-muted-foreground">
                No quizzes attempted yet.
              </p>
            ) : (
              <div className="space-y-1.5">
                {recent_assessments.slice(0, 3).map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between rounded-xl border border-border bg-muted/20 px-3 py-2 text-xs"
                  >
                    <span className="truncate font-medium text-foreground">
                      {item.subject_name || 'Assessment'}
                    </span>
                    <span className="font-mono text-muted-foreground">
                      {Math.round(item.score_percent)}%
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>

      <section className="rounded-2xl border border-border bg-card p-4 sm:p-5">
        <div className="mb-4 flex items-center gap-3">
          <div className="rounded-xl bg-red-500/10 p-2 text-red-500">
            <Play className="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-foreground">YouTube recommendations</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Videos based on mind-map topics from your uploaded materials.
            </p>
          </div>
        </div>

        {materialsLoading ||
        videoMaterialsLoading ||
        mindMapsLoading ||
        videoMindMapsLoading ||
        topicExtractionLoading ? (
          <p className="rounded-xl border border-border bg-muted/20 px-4 py-6 text-center text-xs text-muted-foreground">
            Finding topics from your study materials...
          </p>
        ) : videoMaterialsError ||
          mindMapsError ||
          videoMindMapsError ||
          topicExtractionError ? (
          <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-xs text-destructive">
            {formatApiError(
              videoMaterialsError ||
                mindMapsError ||
                videoMindMapsError ||
                topicExtractionError,
            )}
          </p>
        ) : videoRecommendations.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border px-4 py-6 text-center">
            <p className="text-xs text-muted-foreground">
              Add study materials to get video recommendations for their topics.
            </p>
            <Link
              href="/materials"
              className="mt-2 inline-flex text-xs font-medium text-primary hover:underline"
            >
              Add study material
            </Link>
          </div>
        ) : (
          youtubeLoading ? (
            <p className="rounded-xl border border-border bg-muted/20 px-4 py-6 text-center text-xs text-muted-foreground">
              Finding study videos...
            </p>
          ) : youtubeError ? (
            <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-xs text-destructive">
              {formatApiError(youtubeError)}
            </p>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {videoRecommendations.map((recommendation) => {
                const videos = youtubeResults
                  ?.find((result) => result.query === recommendation.query)
                  ?.videos ?? []
                if (videos.length === 0) {
                  return (
                    <article
                      key={recommendation.id}
                      className="rounded-xl border border-dashed border-border bg-muted/20 p-4"
                    >
                      <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                        {recommendation.subjectName}
                      </p>
                      <h3 className="mt-1 text-sm font-semibold text-foreground">
                        {recommendation.sourceTitle}
                      </h3>
                      <p className="mt-1 text-xs text-muted-foreground">{recommendation.topic}</p>
                      <p className="mt-3 text-xs text-muted-foreground">
                        No matching videos found for this material.
                      </p>
                    </article>
                  )
                }
                return (
                  <div key={recommendation.id} className="contents">
                    {videos.map((video) => (
                      <article
                        key={`${recommendation.id}-${video.video_id}`}
                        className="overflow-hidden rounded-xl border border-border bg-muted/20"
                      >
                        <div className="relative aspect-video bg-black">
                          <iframe
                            src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(video.video_id)}`}
                            title={video.title}
                            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                            referrerPolicy="strict-origin-when-cross-origin"
                            allowFullScreen
                            loading="lazy"
                            className="absolute inset-0 h-full w-full"
                          />
                        </div>
                        <div className="p-3">
                          <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                            {recommendation.subjectName} · {recommendation.sourceTitle}
                          </p>
                          <p className="mt-1 text-xs font-medium text-red-500">
                            {recommendation.topic}
                          </p>
                          <h3 className="mt-1 line-clamp-2 text-sm font-semibold text-foreground">
                            {video.title}
                          </h3>
                          {video.channel_title && (
                            <p className="mt-1 truncate text-xs text-muted-foreground">
                              {video.channel_title}
                            </p>
                          )}
                        </div>
                      </article>
                    ))}
                  </div>
                )
              })}
            </div>
          )
        )}
      </section>
    </div>
  )
}
