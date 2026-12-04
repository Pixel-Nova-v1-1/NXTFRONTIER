import { QueryClient } from '@tanstack/react-query'
import { isNotFoundError } from '@/lib/utils/error-handler'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60 * 1000,
      gcTime: 10 * 60 * 1000,
      retry: (failureCount, error) => !isNotFoundError(error) && failureCount < 2,
      refetchOnWindowFocus: false,
    },
    mutations: {
      retry: false,
    },
  },
})

export const QUERY_KEYS = {
  dashboard: ['dashboard'] as const,
  subjects: ['subjects'] as const,
  subject: (id: string) => ['subjects', id] as const,
  materials: (subjectId?: string) => ['materials', subjectId ?? 'all'] as const,
  material: (id: string) => ['material', id] as const,
  tutorSessions: (subjectId?: string) => ['tutor-sessions', subjectId ?? 'all'] as const,
  tutorSession: (id: string) => ['tutor-session', id] as const,
  quizzes: (subjectId?: string) => ['quizzes', subjectId ?? 'all'] as const,
  quiz: (id: string) => ['quiz', id] as const,
  attempts: (subjectId?: string) => ['attempts', subjectId ?? 'all'] as const,
  knowledgeMap: (subjectId?: string) => ['knowledge-map', subjectId ?? 'all'] as const,
  mindMaps: (subjectId?: string, materialId?: string) =>
    ['mind-maps', subjectId ?? 'all', materialId ?? 'all'] as const,
  mindMap: (id: string) => ['mind-map', id] as const,
  learningPath: (subjectId?: string) => ['learning-path', subjectId ?? 'all'] as const,
  history: (subjectId?: string) => ['history', subjectId ?? 'all'] as const,
  settings: ['settings'] as const,
}
