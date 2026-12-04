'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { novaApi } from '@/lib/api/novastudy'
import { QUERY_KEYS } from '@/lib/api/query-client'
import { formatApiError } from '@/lib/utils/error-handler'

export function useDashboard() {
  return useQuery({
    queryKey: QUERY_KEYS.dashboard,
    queryFn: novaApi.getDashboard,
  })
}

export function useSubjects() {
  return useQuery({
    queryKey: QUERY_KEYS.subjects,
    queryFn: novaApi.listSubjects,
  })
}

export function useSubject(id: string) {
  return useQuery({
    queryKey: QUERY_KEYS.subject(id),
    queryFn: () => novaApi.getSubject(id),
    enabled: Boolean(id),
  })
}

export function useCreateSubject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: novaApi.createSubject,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: QUERY_KEYS.subjects })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      toast.success('Subject created')
    },
    onError: (err) => toast.error(formatApiError(err)),
  })
}

export function useDeleteSubject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: novaApi.deleteSubject,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: QUERY_KEYS.subjects })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      qc.invalidateQueries({ queryKey: ['materials'] })
      toast.success('Subject deleted')
    },
    onError: (err) => toast.error(formatApiError(err)),
  })
}

export function useMaterials(subjectId?: string) {
  return useQuery({
    queryKey: QUERY_KEYS.materials(subjectId),
    queryFn: () => novaApi.listMaterials(subjectId),
    refetchInterval: (query) => {
      const items = query.state.data
      const hasPending = items?.some(
        (m) => m.processing_status === 'pending' || m.processing_status === 'processing'
      )
      return hasPending ? 2000 : false
    },
  })
}

export function useMaterial(id: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.material(id || ''),
    queryFn: () => novaApi.getMaterial(id!),
    enabled: Boolean(id),
  })
}

export function useUploadMaterial() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (formData: FormData) => novaApi.uploadMaterial(formData),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['materials'] })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.subjects })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      toast.success('Study material uploaded')
    },
    onError: (err) => toast.error(formatApiError(err)),
  })
}

export function useDeleteMaterial() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: novaApi.deleteMaterial,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['materials'] })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.subjects })
      toast.success('Study material deleted')
    },
    onError: (err) => toast.error(formatApiError(err)),
  })
}

export function useKnowledgeMap(subjectId?: string) {
  return useQuery({
    queryKey: QUERY_KEYS.knowledgeMap(subjectId),
    queryFn: () => novaApi.getKnowledgeMap(subjectId),
  })
}

export function useLearningPath(subjectId?: string) {
  return useQuery({
    queryKey: QUERY_KEYS.learningPath(subjectId),
    queryFn: () => novaApi.getLearningPath(subjectId, false),
  })
}

export function useCompleteRecommendation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: novaApi.completeRecommendation,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['learning-path'] })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      qc.invalidateQueries({ queryKey: ['knowledge-map'] })
      toast.success('Activity marked as completed')
    },
    onError: (err) => toast.error(formatApiError(err)),
  })
}

export function useHistory(subjectId?: string) {
  return useQuery({
    queryKey: QUERY_KEYS.history(subjectId),
    queryFn: () => novaApi.getHistory(subjectId),
  })
}

export function useSettings() {
  return useQuery({
    queryKey: QUERY_KEYS.settings,
    queryFn: novaApi.getSettings,
  })
}

export function useUpdateSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: novaApi.updateSettings,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: QUERY_KEYS.settings })
      qc.invalidateQueries({ queryKey: QUERY_KEYS.dashboard })
      toast.success('Settings saved')
    },
    onError: (err) => toast.error(formatApiError(err)),
  })
}
