export type ProgressMode = 'determinate' | 'stage_estimated' | 'indeterminate'

export type OperationLifecycle =
  | 'idle'
  | 'preparing'
  | 'processing'
  | 'finalizing'
  | 'completed'
  | 'failed'
  | 'cancelled'

export type OperationType =
  | 'document_upload'
  | 'document_reprocess'
  | 'tutor'
  | 'quiz_generation'
  | 'answer_evaluation'
  | 'learning_path'
  | 'mind_map'
  | 'mind_map_expand'
  | 'concept_extraction'
  | 'classroom_import'
  | 'generic'

export interface ProgressState {
  operationId: string
  operationType: OperationType
  title?: string
  lifecycle: OperationLifecycle
  mode: ProgressMode
  percent: number
  stage: string
  stageLabel: string
  description?: string
  stageMin?: number
  stageMax?: number
  error?: string
  resultId?: string
  startedAt: number
  updatedAt: number
  seq: number
  canCancel?: boolean
}

export interface BackendProgressEvent {
  operation_id: string
  operation_type?: OperationType
  lifecycle: OperationLifecycle
  mode: ProgressMode
  percent: number
  stage: string
  stage_label: string
  description?: string | null
  stage_min?: number | null
  stage_max?: number | null
  error?: string | null
  result_id?: string | null
  updated_at?: string
  seq?: number
}

export interface StartOperationOptions {
  operationId?: string
  operationType: OperationType
  title?: string
  mode?: ProgressMode
  lifecycle?: OperationLifecycle
  percent?: number
  stage?: string
  stageLabel: string
  description?: string
  stageMin?: number
  stageMax?: number
  canCancel?: boolean
}

export const TERMINAL_LIFECYCLES: ReadonlySet<OperationLifecycle> = new Set([
  'completed',
  'failed',
  'cancelled',
])

export function isTerminalLifecycle(lifecycle: OperationLifecycle): boolean {
  return TERMINAL_LIFECYCLES.has(lifecycle)
}

export function createOperationId(prefix = 'op'): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}_${crypto.randomUUID().replace(/-/g, '').slice(0, 16)}`
  }
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`
}

export const OPERATION_INITIAL_PRESETS: Record<
  OperationType,
  Pick<StartOperationOptions, 'mode' | 'percent' | 'stage' | 'stageLabel' | 'description'>
> = {
  document_upload: {
    mode: 'determinate',
    percent: 2,
    stage: 'preparing',
    stageLabel: 'Preparing document',
    description: 'Validating file type and preparing secure upload...',
  },
  document_reprocess: {
    mode: 'stage_estimated',
    percent: 15,
    stage: 'extracting',
    stageLabel: 'Re-extracting document text / OCR',
    description: 'Running extraction pipeline and rebuilding vector index...',
  },
  tutor: {
    mode: 'determinate',
    percent: 6,
    stage: 'preparing',
    stageLabel: 'Retrieving study material',
    description: 'Searching uploaded sources and preparing tutor context...',
  },
  quiz_generation: {
    mode: 'determinate',
    percent: 8,
    stage: 'analyzing',
    stageLabel: 'Analyzing study materials',
    description: 'Selecting relevant concepts and passages...',
  },
  answer_evaluation: {
    mode: 'determinate',
    percent: 8,
    stage: 'submitting',
    stageLabel: 'Submitting answers',
    description: 'Grading responses and calculating score...',
  },
  learning_path: {
    mode: 'determinate',
    percent: 10,
    stage: 'analyzing_history',
    stageLabel: 'Analyzing study history',
    description: 'Checking concept mastery and knowledge gaps...',
  },
  mind_map: {
    mode: 'determinate',
    percent: 10,
    stage: 'retrieving',
    stageLabel: 'Gathering study excerpts',
    description: 'Reading key concepts and sections for mapping...',
  },
  mind_map_expand: {
    mode: 'determinate',
    percent: 14,
    stage: 'retrieving',
    stageLabel: 'Expanding mind map branch',
    description: 'Finding deeper grounded subtopics...',
  },
  concept_extraction: {
    mode: 'determinate',
    percent: 10,
    stage: 'retrieving',
    stageLabel: 'Analyzing study passages',
    description: 'Extracting concepts and prerequisite relationships...',
  },
  classroom_import: {
    mode: 'determinate',
    percent: 8,
    stage: 'connecting',
    stageLabel: 'Importing from Google Classroom',
    description: 'Fetching coursework details and attachments...',
  },
  generic: {
    mode: 'indeterminate',
    percent: 0,
    stage: 'working',
    stageLabel: 'Working...',
  },
}
