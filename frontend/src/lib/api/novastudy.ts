import apiClient from '@/lib/api/client'
import type {
  AttemptSummary,
  ClassroomCourse,
  ClassroomCoursework,
  ClassroomImportResponse,
  ClassroomStatus,
  Concept,
  DashboardData,
  KnowledgeGap,
  LearningRecommendation,
  MindMapDetail,
  MindMapSummary,
  MindMapTopicExtraction,
  MistakeRecord,
  PrerequisiteEdge,
  QuizDetail,
  QuizSubmitResponse,
  QuizSummary,
  SettingsData,
  StudyMaterial,
  Subject,
  SubjectDetail,
  TutorSessionDetail,
  TutorSessionSummary,
  TutorTurnResponse,
  YoutubeVideoSearchResult,
} from '@/lib/types/novastudy'

export const novaApi = {
  // Dashboard
  getDashboard: async (): Promise<DashboardData> => {
    const { data } = await apiClient.get('/dashboard')
    return data
  },

  // Subjects & Concepts
  listSubjects: async (): Promise<Subject[]> => {
    const { data } = await apiClient.get('/subjects')
    return data
  },
  getSubject: async (id: string): Promise<SubjectDetail> => {
    const { data } = await apiClient.get(`/subjects/${id}`)
    return data
  },
  createSubject: async (payload: {
    name: string
    description?: string
    color_token?: string
    exam_date?: string | null
  }): Promise<Subject> => {
    const { data } = await apiClient.post('/subjects', payload)
    return data
  },
  updateSubject: async (
    id: string,
    payload: { name?: string; description?: string; color_token?: string; exam_date?: string | null }
  ): Promise<SubjectDetail> => {
    const { data } = await apiClient.put(`/subjects/${id}`, payload)
    return data
  },
  deleteSubject: async (id: string) => {
    const { data } = await apiClient.delete(`/subjects/${id}`)
    return data
  },
  createConcept: async (
    subjectId: string,
    payload: { name: string; description?: string; difficulty?: 'easy' | 'medium' | 'hard' }
  ) => {
    const { data } = await apiClient.post(`/subjects/${subjectId}/concepts`, payload)
    return data
  },
  deleteConcept: async (conceptId: string) => {
    const { data } = await apiClient.delete(`/concepts/${conceptId}`)
    return data
  },
  extractConcepts: async (
    subjectId: string,
    materialId?: string,
    options?: { operationId?: string; signal?: AbortSignal },
  ) => {
    const { data } = await apiClient.post(
      `/subjects/${subjectId}/concepts/extract`,
      null,
      {
        params: {
          ...(materialId ? { material_id: materialId } : {}),
          ...(options?.operationId ? { operation_id: options.operationId } : {}),
        },
        signal: options?.signal,
      },
    )
    return data
  },
  addPrerequisite: async (payload: {
    concept_id: string
    prerequisite_concept_id: string
    strength?: 'required' | 'recommended'
  }) => {
    const { data } = await apiClient.post('/prerequisites', payload)
    return data
  },
  removePrerequisite: async (id: string) => {
    const { data } = await apiClient.delete(`/prerequisites/${id}`)
    return data
  },

  // Study Materials
  listMaterials: async (subjectId?: string): Promise<StudyMaterial[]> => {
    const { data } = await apiClient.get('/materials', {
      params: subjectId ? { subject_id: subjectId } : undefined,
    })
    return data
  },
  getMaterial: async (id: string): Promise<StudyMaterial> => {
    const { data } = await apiClient.get(`/materials/${id}`)
    return data
  },
  uploadMaterial: async (
    formData: FormData,
    onUploadProgress?: (percent: number) => void,
    options?: { signal?: AbortSignal },
  ): Promise<StudyMaterial> => {
    const { data } = await apiClient.post('/materials/upload', formData, {
      signal: options?.signal,
      onUploadProgress: (evt) => {
        if (onUploadProgress && evt.total && evt.total > 0) {
          onUploadProgress(Math.min(100, Math.round((evt.loaded * 100) / evt.total)))
        }
      },
    })
    return data
  },
  getMaterialSignedUrl: async (
    id: string
  ): Promise<{ document_id: string; signed_url: string; expires_in: number }> => {
    const { data } = await apiClient.get(`/materials/${id}/signed-url`)
    return data
  },
  reprocessMaterial: async (
    id: string,
    options?: { operationId?: string; signal?: AbortSignal },
  ): Promise<StudyMaterial> => {
    const { data } = await apiClient.post(`/materials/${id}/reprocess`, null, {
      params: options?.operationId ? { operation_id: options.operationId } : undefined,
      signal: options?.signal,
    })
    return data
  },
  deleteMaterial: async (id: string) => {
    const { data } = await apiClient.delete(`/materials/${id}`)
    return data
  },

  // AI Tutor
  sendTutorMessage: async (
    payload: {
      message: string
      subject_id?: string | null
      material_id?: string | null
      session_id?: string | null
      explanation_depth?: 'simple' | 'standard' | 'detailed'
      operation_id?: string
    },
    options?: { signal?: AbortSignal },
  ): Promise<TutorTurnResponse> => {
    const { data } = await apiClient.post('/tutor/message', payload, {
      signal: options?.signal,
    })
    return data
  },
  listTutorSessions: async (subjectId?: string): Promise<TutorSessionSummary[]> => {
    const { data } = await apiClient.get('/tutor/sessions', {
      params: subjectId ? { subject_id: subjectId } : undefined,
    })
    return data
  },
  getTutorSession: async (id: string): Promise<TutorSessionDetail> => {
    const { data } = await apiClient.get(`/tutor/sessions/${id}`)
    return data
  },
  deleteTutorSession: async (id: string) => {
    const { data } = await apiClient.delete(`/tutor/sessions/${id}`)
    return data
  },

  // Assessments
  listQuizzes: async (subjectId?: string): Promise<QuizSummary[]> => {
    const { data } = await apiClient.get('/assessments/quizzes', {
      params: subjectId ? { subject_id: subjectId } : undefined,
    })
    return data
  },
  getQuiz: async (id: string): Promise<QuizDetail> => {
    const { data } = await apiClient.get(`/assessments/quizzes/${id}`)
    return data
  },
  generateQuiz: async (
    payload: {
      subject_id: string
      material_id?: string | null
      concept_id?: string | null
      topic?: string | null
      difficulty: 'easy' | 'medium' | 'hard'
      num_questions: number
      question_types: Array<'mcq' | 'true_false' | 'short_answer'>
      operation_id?: string
    },
    options?: { signal?: AbortSignal },
  ): Promise<QuizDetail> => {
    const { data } = await apiClient.post('/assessments/generate', payload, {
      signal: options?.signal,
    })
    return data
  },
  submitQuiz: async (
    quizId: string,
    payload: {
      answers: Array<{ question_id: string; student_answer: string }>
      time_taken_seconds: number
      operation_id?: string
    },
    options?: { signal?: AbortSignal },
  ): Promise<QuizSubmitResponse> => {
    const { data } = await apiClient.post(`/assessments/quizzes/${quizId}/submit`, payload, {
      signal: options?.signal,
    })
    return data
  },
  listAttempts: async (subjectId?: string): Promise<AttemptSummary[]> => {
    const { data } = await apiClient.get('/assessments/attempts', {
      params: subjectId ? { subject_id: subjectId } : undefined,
    })
    return data
  },

  // Knowledge Map & Gaps
  getKnowledgeMap: async (subjectId?: string): Promise<{
    summary: {
      total_concepts: number
      mastered: number
      developing: number
      weak: number
      not_started: number
    }
    concepts: Concept[]
    prerequisites: PrerequisiteEdge[]
    gaps: KnowledgeGap[]
  }> => {
    const { data } = await apiClient.get('/knowledge-map', {
      params: subjectId ? { subject_id: subjectId } : undefined,
    })
    return data
  },

  // Learning Path
  getLearningPath: async (
    subjectId?: string,
    refresh = false,
    options?: { operationId?: string; signal?: AbortSignal },
  ): Promise<{
    recommended: LearningRecommendation[]
    completed: LearningRecommendation[]
  }> => {
    const { data } = await apiClient.get('/learning-path', {
      params: {
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(refresh ? { refresh: true } : {}),
        ...(options?.operationId ? { operation_id: options.operationId } : {}),
      },
      signal: options?.signal,
    })
    return data
  },
  completeRecommendation: async (id: string) => {
    const { data } = await apiClient.post(`/learning-path/${id}/complete`)
    return data
  },

  // Learning History
  getHistory: async (subjectId?: string): Promise<{
    quiz_history: AttemptSummary[]
    study_sessions: TutorSessionSummary[]
    recurring_mistakes: MistakeRecord[]
    progress_timeline: Array<{
      date: string
      score_percent: number
      quiz_title: string
      subject_name: string
    }>
  }> => {
    const { data } = await apiClient.get('/history', {
      params: subjectId ? { subject_id: subjectId } : undefined,
    })
    return data
  },

  // Settings
  getSettings: async (): Promise<SettingsData> => {
    const { data } = await apiClient.get('/settings')
    return data
  },
  updateSettings: async (payload: {
    name?: string
    email?: string | null
    study_goal?: string
    preferred_difficulty?: 'easy' | 'medium' | 'hard'
    daily_target_minutes?: number
  }): Promise<SettingsData> => {
    const { data } = await apiClient.put('/settings', payload)
    return data
  },

  // NotebookLM-style Mind Maps
  listMindMaps: async (subjectId?: string, materialId?: string): Promise<MindMapSummary[]> => {
    const { data } = await apiClient.get('/mind-maps', {
      params: {
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(materialId ? { material_id: materialId } : {}),
      },
    })
    return data
  },
  getMindMap: async (id: string): Promise<MindMapDetail> => {
    const { data } = await apiClient.get(`/mind-maps/${id}`)
    return data
  },
  extractMindMapTopics: async (
    payload: {
      subject_id: string
      material_id?: string | null
      focus_topic?: string | null
    },
    options?: { signal?: AbortSignal },
  ): Promise<MindMapTopicExtraction> => {
    const { data } = await apiClient.post('/mind-maps/topics', payload, {
      signal: options?.signal,
    })
    return data
  },
  generateMindMap: async (
    payload: {
      subject_id: string
      material_id?: string | null
      focus_topic?: string | null
      operation_id?: string
    },
    options?: { signal?: AbortSignal },
  ): Promise<MindMapDetail> => {
    const { data } = await apiClient.post('/mind-maps/generate', payload, {
      signal: options?.signal,
    })
    return data
  },
  expandMindMapNode: async (
    mindMapId: string,
    nodeId: string,
    options?: { operationId?: string; signal?: AbortSignal },
  ): Promise<MindMapDetail> => {
    const { data } = await apiClient.post(
      `/mind-maps/${mindMapId}/expand`,
      { node_id: nodeId, operation_id: options?.operationId },
      { signal: options?.signal },
    )
    return data
  },
  deleteMindMap: async (id: string) => {
    const { data } = await apiClient.delete(`/mind-maps/${id}`)
    return data
  },

  // YouTube
  searchYoutubeVideos: async (queries: string[]): Promise<YoutubeVideoSearchResult[]> => {
    const { data } = await apiClient.post('/youtube/search', { queries })
    return data.results
  },

  // Google Classroom
  getClassroomStatus: async (): Promise<ClassroomStatus> => {
    const { data } = await apiClient.get('/classroom/status')
    return data
  },
  startClassroomOAuth: async (): Promise<{ authorization_url: string }> => {
    const { data } = await apiClient.get('/classroom/oauth/start')
    return data
  },
  disconnectClassroom: async () => {
    const { data } = await apiClient.delete('/classroom/connection')
    return data
  },
  listClassroomCourses: async (): Promise<ClassroomCourse[]> => {
    const { data } = await apiClient.get('/classroom/courses')
    return data
  },
  listClassroomCoursework: async (
    courseId: string,
    subjectId: string
  ): Promise<ClassroomCoursework[]> => {
    const { data } = await apiClient.get(
      `/classroom/courses/${encodeURIComponent(courseId)}/coursework`,
      { params: { subject_id: subjectId } }
    )
    return data
  },
  importClassroomCoursework: async (
    payload: {
      course_id: string
      coursework_id: string
      subject_id: string
      item_type?: 'assignment' | 'material'
      operation_id?: string
    },
    options?: { signal?: AbortSignal },
  ): Promise<ClassroomImportResponse> => {
    const { data } = await apiClient.post('/classroom/import', payload, {
      signal: options?.signal,
    })
    return data
  },
}
