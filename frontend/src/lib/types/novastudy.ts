export interface Subject {
  id: string
  user_id: string
  name: string
  description: string
  color_token: string
  exam_date?: string | null
  material_count: number
  concept_count: number
  mastery_percent: number
  created_at: string
  updated_at: string
}

export interface StudyMaterial {
  id: string
  subject_id: string
  subject_name?: string
  title: string
  file_name: string
  file_type: string
  file_size: number
  compressed_size?: number | null
  page_count: number
  status?: string
  processing_status: 'pending' | 'processing' | 'completed' | 'failed'
  processing_error?: string | null
  error_message?: string | null
  extraction_method?: string | null
  flagged_for_review?: boolean
  extracted_text?: string | null
  chunk_count?: number
  chunks?: MaterialChunk[]
  created_at: string
  updated_at: string
}

export interface MaterialChunk {
  id: string
  chunk_index: number
  page_number?: number | null
  slide_number?: number | null
  section_title?: string | null
  content: string
  token_count: number
}

export interface Concept {
  id: string
  subject_id: string
  subject_name?: string
  name: string
  description: string
  difficulty: 'easy' | 'medium' | 'hard'
  source_material_id?: string | null
  attempts_count: number
  correct_count: number
  incorrect_count?: number
  accuracy: number
  mastery_score: number
  mastery_level: 'not_started' | 'weak' | 'developing' | 'mastered'
  current_difficulty?: 'easy' | 'medium' | 'hard'
  repeated_mistakes_count?: number
  last_studied_at?: string | null
  created_at: string
}

export interface PrerequisiteEdge {
  id: string
  concept_id: string
  concept_name: string
  prerequisite_concept_id: string
  prerequisite_name: string
  strength: 'required' | 'recommended'
}

export interface SubjectDetail extends Subject {
  materials: StudyMaterial[]
  concepts: Concept[]
  prerequisites: PrerequisiteEdge[]
}

export interface TutorCitation {
  chunk_id: string
  material_id: string
  material_title: string
  page_number?: number | null
  slide_number?: number | null
  citation: string
  excerpt: string
}

export interface ToolActivityItem {
  tool: string
  status: 'completed' | 'failed'
  summary: string
  duration_ms: string
}

export interface TutorMessage {
  role: 'user' | 'assistant'
  content: string
  citations?: TutorCitation[]
  activity_timeline?: ToolActivityItem[]
  suggested_followups?: string[]
  quiz_id?: string | null
  timestamp: string
}

export interface TutorSessionSummary {
  id: string
  subject_id?: string | null
  subject_name?: string | null
  material_id?: string | null
  title: string
  explanation_depth: 'simple' | 'standard' | 'detailed'
  message_count: number
  created_at: string
  updated_at: string
}

export interface TutorSessionDetail extends TutorSessionSummary {
  messages: TutorMessage[]
}

export interface TutorTurnResponse {
  session_id: string
  intent: string
  answer: string
  citations: TutorCitation[]
  activity_timeline: ToolActivityItem[]
  suggested_followups: string[]
  generated_quiz?: QuizDetail | null
  latency_ms: number
}

export interface QuizQuestion {
  id: string
  quiz_id: string
  concept_id?: string | null
  question_type: 'mcq' | 'true_false' | 'short_answer'
  difficulty: 'easy' | 'medium' | 'hard'
  prompt: string
  options: string[]
  source_reference?: string | null
}

export interface QuizSummary {
  id: string
  subject_id: string
  subject_name?: string
  material_id?: string | null
  concept_id?: string | null
  title: string
  difficulty: 'easy' | 'medium' | 'hard'
  question_count: number
  attempt_count?: number
  best_score?: number | null
  created_at: string
}

export interface QuizDetail extends QuizSummary {
  questions: QuizQuestion[]
}

export interface QuestionResult {
  question_id: string
  prompt: string
  question_type: string
  concept_id?: string | null
  student_answer: string
  correct_answer: string
  is_correct: boolean
  score: number
  explanation: string
  feedback: string
  source_reference?: string | null
}

export interface QuizSubmitResponse {
  attempt_id: string
  quiz_id: string
  subject_id: string
  total_questions: number
  correct_count: number
  score_percent: number
  difficulty: string
  completed_at: string
  results: QuestionResult[]
}

export interface AttemptSummary {
  id: string
  quiz_id: string
  quiz_title: string
  subject_id: string
  subject_name: string
  total_questions: number
  correct_count: number
  score_percent: number
  difficulty: string
  time_taken_seconds: number
  completed_at: string
}

export interface KnowledgeGap {
  concept_id: string
  concept_name: string
  subject_id: string
  subject_name: string
  mastery_score: number
  mastery_level: string
  accuracy: number
  attempts_count: number
  gap_types: string[]
  weak_prerequisites: Array<{ concept_id: string; name: string; mastery_score: number }>
  severity: number
  reason: string
}

export interface LearningRecommendation {
  id: string
  subject_id: string
  subject_name?: string
  concept_id?: string | null
  concept_name?: string | null
  activity_type:
    | 'learn_concept'
    | 'revise_topic'
    | 'ask_tutor'
    | 'take_quiz'
    | 'practice_weak'
    | 'attempt_harder'
  title: string
  reason: string
  priority_score: number
  status: 'pending' | 'completed'
  mastery_score?: number
  mastery_level?: string
  completed_at?: string | null
  created_at: string
}

export interface MistakeRecord {
  id: string
  concept_id: string
  concept_name: string
  subject_id: string
  subject_name?: string
  mistake_category: string
  misconception_summary: string
  occurrence_count: number
  last_seen_at: string
}

export interface DashboardData {
  student: {
    name: string
    study_goal: string
  }
  overview: {
    subject_count: number
    tracked_concepts: number
    mastered_count: number
    developing_count: number
    weak_count: number
    average_mastery_percent: number
    total_assessments: number
    average_assessment_score: number
  }
  subjects: Subject[]
  weak_concepts: KnowledgeGap[]
  recommended_activities: LearningRecommendation[]
  recent_assessments: AttemptSummary[]
  recent_sessions: Array<{
    id: string
    title: string
    session_type: string
    subject_id?: string | null
    subject_name?: string | null
    updated_at: string
  }>
}

export interface SettingsData {
  profile: {
    id: string
    name: string
    email?: string | null
    study_goal: string
    preferred_difficulty: 'easy' | 'medium' | 'hard'
    daily_target_minutes: number
  }
  ai: {
    provider: string
    configured: boolean
    model: string
    embedding_model: string
    routing_mode?: string
    fallback_enabled?: boolean
    configured_providers?: string[]
    providers?: Record<
      string,
      {
        configured: boolean
        available: boolean
        default_model: string
        reasoning_model: string
      }
    >
    usage_by_provider?: Array<{
      provider: string
      total_requests: number
      successful_requests: number
      cached_hits: number
      fallback_requests: number
      avg_latency_ms?: number | null
    }>
  }
}

export interface MindMapNode {
  id: string
  label: string
  summary: string
  depth: number
  color_key: string
  citations: string[]
  mastery_level?: 'not_started' | 'weak' | 'developing' | 'mastered' | null
  children: MindMapNode[]
}

export interface MindMapSummary {
  id: string
  subject_id: string
  subject_name?: string
  material_id?: string | null
  material_title?: string | null
  title: string
  focus_topic?: string | null
  node_count: number
  source_summary?: string | null
  provider?: string | null
  model?: string | null
  created_at: string
  updated_at: string
}

export interface MindMapDetail extends MindMapSummary {
  root_node: MindMapNode
}

export interface MindMapTopicExtraction {
  subject_id: string
  material_id: string | null
  root_node: MindMapNode
}

export interface ClassroomStatus {
  configured: boolean
  connected: boolean
  connected_at?: string | null
}

export interface YoutubeVideo {
  video_id: string
  title: string
  description: string
  thumbnail_url: string
  channel_title: string
  published_at: string
}

export interface YoutubeVideoSearchResult {
  query: string
  videos: YoutubeVideo[]
}

export interface ClassroomCourse {
  id: string
  name: string
  section?: string | null
  description?: string | null
  alternate_link?: string | null
}

export interface ClassroomCoursework {
  id: string
  course_id: string
  item_type?: 'assignment' | 'material'
  title: string
  description?: string | null
  state?: string | null
  due_date?: { year?: number; month?: number; day?: number } | null
  materials: Array<Record<string, unknown>>
  alternate_link?: string | null
  already_imported: boolean
}

export interface ClassroomImportResponse {
  already_imported: boolean
  imported_attachment_count: number
  imported_materials: Array<
    Pick<
      StudyMaterial,
      | 'id'
      | 'subject_id'
      | 'title'
      | 'file_name'
      | 'file_type'
      | 'file_size'
      | 'page_count'
      | 'processing_status'
      | 'processing_error'
      | 'created_at'
      | 'updated_at'
    >
  >
}
