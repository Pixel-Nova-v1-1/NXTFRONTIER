-- =============================================================================
-- Nova Study — Supabase PostgreSQL + pgvector + Storage + RLS Schema (v1)
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- -----------------------------------------------------------------------------
-- 1. User Profiles & Learner Profiles
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    display_name TEXT NOT NULL DEFAULT 'Student',
    avatar_url TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.learner_profiles (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT 'Student',
    email TEXT,
    study_goal TEXT NOT NULL DEFAULT 'Build deep understanding and close weak concept gaps',
    preferred_difficulty TEXT NOT NULL DEFAULT 'medium'
        CHECK (preferred_difficulty IN ('easy', 'medium', 'hard')),
    daily_target_minutes INTEGER NOT NULL DEFAULT 30,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 2. Subjects
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.subjects (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    color_token TEXT NOT NULL DEFAULT 'fern',
    exam_date TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_subjects_user ON public.subjects(user_id, updated_at DESC);

-- -----------------------------------------------------------------------------
-- 3. Documents (metadata for private Supabase Storage files)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT REFERENCES public.subjects(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    filename TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    storage_path TEXT NOT NULL UNIQUE,
    compressed_storage_path TEXT,
    mime_type TEXT NOT NULL,
    file_size BIGINT NOT NULL CHECK (file_size >= 0),
    compressed_size BIGINT CHECK (compressed_size IS NULL OR compressed_size >= 0),
    file_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (status IN (
            'uploaded', 'queued', 'extracting', 'extracted',
            'chunking', 'embedding', 'ready', 'failed'
        )),
    extraction_method TEXT,
    page_count INTEGER NOT NULL DEFAULT 0,
    extracted_text TEXT,
    raw_extracted_text TEXT,
    extraction_metadata_json JSONB,
    flagged_for_review BOOLEAN NOT NULL DEFAULT FALSE,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_documents_user ON public.documents(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_user_subject ON public.documents(user_id, subject_id);
CREATE INDEX IF NOT EXISTS idx_documents_user_hash ON public.documents(user_id, file_hash);

-- -----------------------------------------------------------------------------
-- 4. Document Chunks & pgvector Embeddings (3072-dim for gemini-embedding-001)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT REFERENCES public.subjects(id) ON DELETE SET NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    page_number INTEGER,
    slide_number INTEGER,
    section_title TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    content_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS idx_document_chunks_doc ON public.document_chunks(document_id, chunk_index);
CREATE INDEX IF NOT EXISTS idx_document_chunks_user ON public.document_chunks(user_id, subject_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_fts ON public.document_chunks USING gin (to_tsvector('english', content));

CREATE TABLE IF NOT EXISTS public.document_embeddings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    chunk_id UUID NOT NULL REFERENCES public.document_chunks(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    embedding VECTOR(3072) NOT NULL,
    embedding_model TEXT NOT NULL DEFAULT 'gemini-embedding-001',
    embedding_version TEXT NOT NULL DEFAULT 'v1',
    embedding_dimension INTEGER NOT NULL DEFAULT 3072,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (chunk_id, embedding_model)
);
CREATE INDEX IF NOT EXISTS idx_document_embeddings_doc ON public.document_embeddings(document_id);
CREATE INDEX IF NOT EXISTS idx_document_embeddings_user ON public.document_embeddings(user_id);
-- pgvector 0.8+ halfvec cast enables fast HNSW cosine index for 3072-dim embeddings
CREATE INDEX IF NOT EXISTS idx_document_embeddings_hnsw
    ON public.document_embeddings
    USING hnsw ((embedding::halfvec(3072)) halfvec_cosine_ops);

-- -----------------------------------------------------------------------------
-- 5. Concepts, Dependencies, Mastery, Quizzes, History, Recommendations
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.concepts (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    difficulty TEXT NOT NULL DEFAULT 'medium',
    source_document_id UUID REFERENCES public.documents(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_concepts_user_subject ON public.concepts(user_id, subject_id);

CREATE TABLE IF NOT EXISTS public.concept_dependencies (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    concept_id TEXT NOT NULL REFERENCES public.concepts(id) ON DELETE CASCADE,
    prerequisite_concept_id TEXT NOT NULL REFERENCES public.concepts(id) ON DELETE CASCADE,
    strength TEXT NOT NULL DEFAULT 'required',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (concept_id, prerequisite_concept_id)
);
CREATE INDEX IF NOT EXISTS idx_concept_deps_user ON public.concept_dependencies(user_id);

CREATE TABLE IF NOT EXISTS public.learner_mastery (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    concept_id TEXT NOT NULL REFERENCES public.concepts(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    attempts_count INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    incorrect_count INTEGER NOT NULL DEFAULT 0,
    accuracy DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    mastery_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    mastery_level TEXT NOT NULL DEFAULT 'not_started',
    current_difficulty TEXT NOT NULL DEFAULT 'easy',
    repeated_mistakes_count INTEGER NOT NULL DEFAULT 0,
    last_studied_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, concept_id)
);
CREATE INDEX IF NOT EXISTS idx_learner_mastery_user_sub ON public.learner_mastery(user_id, subject_id);

CREATE TABLE IF NOT EXISTS public.quizzes (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    document_id UUID REFERENCES public.documents(id) ON DELETE SET NULL,
    concept_id TEXT REFERENCES public.concepts(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    question_count INTEGER NOT NULL DEFAULT 5,
    question_types_json TEXT NOT NULL DEFAULT '["mcq","true_false"]',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_quizzes_user_sub ON public.quizzes(user_id, subject_id);

CREATE TABLE IF NOT EXISTS public.quiz_questions (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    quiz_id TEXT NOT NULL REFERENCES public.quizzes(id) ON DELETE CASCADE,
    concept_id TEXT REFERENCES public.concepts(id) ON DELETE SET NULL,
    document_id UUID REFERENCES public.documents(id) ON DELETE SET NULL,
    question_type TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    prompt TEXT NOT NULL,
    options_json TEXT,
    correct_answer TEXT NOT NULL,
    explanation TEXT NOT NULL,
    source_reference TEXT,
    question_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_quiz_questions_quiz ON public.quiz_questions(quiz_id);

CREATE TABLE IF NOT EXISTS public.quiz_attempts (
    id TEXT PRIMARY KEY,
    quiz_id TEXT NOT NULL REFERENCES public.quizzes(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    total_questions INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    score_percent DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    time_taken_seconds INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'completed',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_sub ON public.quiz_attempts(user_id, subject_id);

CREATE TABLE IF NOT EXISTS public.quiz_answers (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    attempt_id TEXT NOT NULL REFERENCES public.quiz_attempts(id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES public.quiz_questions(id) ON DELETE CASCADE,
    concept_id TEXT REFERENCES public.concepts(id) ON DELETE SET NULL,
    student_answer TEXT NOT NULL,
    is_correct INTEGER NOT NULL DEFAULT 0,
    score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    ai_feedback TEXT,
    mistake_type TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_quiz_answers_attempt ON public.quiz_answers(attempt_id);

CREATE TABLE IF NOT EXISTS public.mistake_records (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    concept_id TEXT NOT NULL REFERENCES public.concepts(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    question_id TEXT,
    attempt_id TEXT,
    mistake_category TEXT NOT NULL DEFAULT 'conceptual_gap',
    misconception_summary TEXT NOT NULL,
    occurrence_count INTEGER NOT NULL DEFAULT 1,
    resolved INTEGER NOT NULL DEFAULT 0,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_mistakes_user_concept ON public.mistake_records(user_id, concept_id);

CREATE TABLE IF NOT EXISTS public.learning_recommendations (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    concept_id TEXT REFERENCES public.concepts(id) ON DELETE SET NULL,
    activity_type TEXT NOT NULL,
    title TEXT NOT NULL,
    reason TEXT NOT NULL,
    priority_score DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'pending',
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_recs_user_status ON public.learning_recommendations(user_id, status);

CREATE TABLE IF NOT EXISTS public.learning_history (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT REFERENCES public.subjects(id) ON DELETE SET NULL,
    document_id UUID REFERENCES public.documents(id) ON DELETE SET NULL,
    session_type TEXT NOT NULL DEFAULT 'tutor',
    title TEXT NOT NULL,
    messages_json TEXT NOT NULL DEFAULT '[]',
    explanation_depth TEXT NOT NULL DEFAULT 'standard',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_learning_history_user ON public.learning_history(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS public.mind_maps (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    document_id UUID REFERENCES public.documents(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    focus_topic TEXT,
    root_node_json TEXT NOT NULL,
    node_count INTEGER NOT NULL DEFAULT 1,
    source_summary TEXT,
    provider TEXT,
    model TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_mind_maps_user_sub ON public.mind_maps(user_id, subject_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS public.agent_execution_logs (
    id TEXT PRIMARY KEY,
    session_id TEXT,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    user_query TEXT NOT NULL,
    intent TEXT NOT NULL DEFAULT 'tutor_query',
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    tool_count INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'success',
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ai_usage_logs (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    task TEXT NOT NULL,
    request_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    input_tokens INTEGER,
    output_tokens INTEGER,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    success INTEGER NOT NULL DEFAULT 1,
    cached INTEGER NOT NULL DEFAULT 0,
    fallback_reason TEXT,
    escalation_reason TEXT,
    estimated_cost_usd DOUBLE PRECISION,
    error_type TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ai_usage_user ON public.ai_usage_logs(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.google_classroom_tokens (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    access_token TEXT NOT NULL,
    refresh_token TEXT,
    token_type TEXT NOT NULL DEFAULT 'Bearer',
    scope TEXT,
    expires_at TIMESTAMPTZ,
    google_email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.google_classroom_sync_items (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL,
    course_name TEXT NOT NULL,
    item_id TEXT NOT NULL,
    item_type TEXT NOT NULL,
    title TEXT NOT NULL,
    subject_id TEXT REFERENCES public.subjects(id) ON DELETE CASCADE,
    document_id UUID REFERENCES public.documents(id) ON DELETE CASCADE,
    source_url TEXT,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, course_id, item_id)
);

CREATE TABLE IF NOT EXISTS public.ai_response_cache (
    cache_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE public.ai_response_cache ENABLE ROW LEVEL SECURITY;

-- -----------------------------------------------------------------------------
-- 6. Automatic Profile Creation on User Signup
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.profiles (id, display_name)
    VALUES (
        NEW.id,
        COALESCE(NEW.raw_user_meta_data->>'display_name', split_part(COALESCE(NEW.email, 'Student'), '@', 1))
    )
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO public.learner_profiles (user_id, name, email)
    VALUES (
        NEW.id,
        COALESCE(NEW.raw_user_meta_data->>'display_name', split_part(COALESCE(NEW.email, 'Student'), '@', 1)),
        NEW.email
    )
    ON CONFLICT (user_id) DO NOTHING;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- -----------------------------------------------------------------------------
-- 7. Row-Level Security (RLS) on EVERY User-Owned Table
-- -----------------------------------------------------------------------------
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS profiles_select_own ON public.profiles;
CREATE POLICY profiles_select_own ON public.profiles FOR SELECT USING (auth.uid() = id);
DROP POLICY IF EXISTS profiles_insert_own ON public.profiles;
CREATE POLICY profiles_insert_own ON public.profiles FOR INSERT WITH CHECK (auth.uid() = id);
DROP POLICY IF EXISTS profiles_update_own ON public.profiles;
CREATE POLICY profiles_update_own ON public.profiles FOR UPDATE USING (auth.uid() = id) WITH CHECK (auth.uid() = id);
DROP POLICY IF EXISTS profiles_delete_own ON public.profiles;
CREATE POLICY profiles_delete_own ON public.profiles FOR DELETE USING (auth.uid() = id);

DO $$
DECLARE
    tbl TEXT;
    tables TEXT[] := ARRAY[
        'learner_profiles',
        'subjects',
        'documents',
        'document_chunks',
        'document_embeddings',
        'concepts',
        'concept_dependencies',
        'learner_mastery',
        'quizzes',
        'quiz_questions',
        'quiz_attempts',
        'quiz_answers',
        'mistake_records',
        'learning_recommendations',
        'learning_history',
        'mind_maps',
        'agent_execution_logs',
        'ai_usage_logs',
        'google_classroom_tokens',
        'google_classroom_sync_items'
    ];
BEGIN
    FOREACH tbl IN ARRAY tables LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I_select_own ON public.%I;', tbl, tbl);
        EXECUTE format('CREATE POLICY %I_select_own ON public.%I FOR SELECT USING (auth.uid() = user_id);', tbl, tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I_insert_own ON public.%I;', tbl, tbl);
        EXECUTE format('CREATE POLICY %I_insert_own ON public.%I FOR INSERT WITH CHECK (auth.uid() = user_id);', tbl, tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I_update_own ON public.%I;', tbl, tbl);
        EXECUTE format('CREATE POLICY %I_update_own ON public.%I FOR UPDATE USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);', tbl, tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I_delete_own ON public.%I;', tbl, tbl);
        EXECUTE format('CREATE POLICY %I_delete_own ON public.%I FOR DELETE USING (auth.uid() = user_id);', tbl, tbl);
    END LOOP;
END $$;

-- -----------------------------------------------------------------------------
-- 8. Private Supabase Storage Bucket & Policies (user-documents)
-- -----------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'user-documents',
    'user-documents',
    FALSE,
    52428800,
    ARRAY[
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'text/plain',
        'text/markdown',
        'image/png',
        'image/jpeg',
        'image/webp',
        'image/bmp',
        'application/gzip'
    ]
)
ON CONFLICT (id) DO UPDATE SET
    public = FALSE,
    file_size_limit = EXCLUDED.file_size_limit;

DROP POLICY IF EXISTS user_docs_select_own ON storage.objects;
CREATE POLICY user_docs_select_own
    ON storage.objects FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'user-documents'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

DROP POLICY IF EXISTS user_docs_insert_own ON storage.objects;
CREATE POLICY user_docs_insert_own
    ON storage.objects FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'user-documents'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

DROP POLICY IF EXISTS user_docs_update_own ON storage.objects;
CREATE POLICY user_docs_update_own
    ON storage.objects FOR UPDATE
    TO authenticated
    USING (
        bucket_id = 'user-documents'
        AND (storage.foldername(name))[1] = auth.uid()::text
    )
    WITH CHECK (
        bucket_id = 'user-documents'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

DROP POLICY IF EXISTS user_docs_delete_own ON storage.objects;
CREATE POLICY user_docs_delete_own
    ON storage.objects FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'user-documents'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

-- -----------------------------------------------------------------------------
-- 9. Secure User-Scoped Vector Retrieval RPC (match_document_chunks)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.match_document_chunks(
    query_embedding VECTOR(3072),
    match_count INTEGER DEFAULT 5,
    p_subject_id TEXT DEFAULT NULL,
    p_document_ids UUID[] DEFAULT NULL,
    p_user_id UUID DEFAULT NULL,
    p_embedding_model TEXT DEFAULT NULL
)
RETURNS TABLE (
    chunk_id UUID,
    document_id UUID,
    document_title TEXT,
    original_filename TEXT,
    subject_id TEXT,
    content TEXT,
    page_number INTEGER,
    slide_number INTEGER,
    section_title TEXT,
    metadata JSONB,
    similarity DOUBLE PRECISION
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
    v_uid UUID;
    v_limit INTEGER;
BEGIN
    v_uid := auth.uid();
    IF v_uid IS NULL THEN
        IF (current_user IN ('postgres', 'service_role', 'supabase_admin') OR current_setting('role', true) IN ('service_role', 'postgres'))
           AND p_user_id IS NOT NULL THEN
            v_uid := p_user_id;
        ELSE
            RAISE EXCEPTION 'Authentication required for match_document_chunks';
        END IF;
    END IF;

    v_limit := GREATEST(1, LEAST(COALESCE(match_count, 5), 25));

    RETURN QUERY
    SELECT
        dc.id AS chunk_id,
        dc.document_id,
        d.title AS document_title,
        d.original_filename,
        dc.subject_id,
        dc.content,
        dc.page_number,
        dc.slide_number,
        dc.section_title,
        dc.metadata,
        (1.0 - ((de.embedding::halfvec(3072)) <=> (query_embedding::halfvec(3072))))::DOUBLE PRECISION AS similarity
    FROM public.document_embeddings de
    JOIN public.document_chunks dc ON dc.id = de.chunk_id
    JOIN public.documents d ON d.id = dc.document_id
    WHERE de.user_id = v_uid
      AND dc.user_id = v_uid
      AND d.user_id = v_uid
      AND (p_subject_id IS NULL OR dc.subject_id = p_subject_id)
      AND (p_document_ids IS NULL OR dc.document_id = ANY(p_document_ids))
      AND (p_embedding_model IS NULL OR de.embedding_model = p_embedding_model)
    ORDER BY (de.embedding::halfvec(3072)) <=> (query_embedding::halfvec(3072)) ASC
    LIMIT v_limit;
END;
$$;

REVOKE ALL ON FUNCTION public.match_document_chunks(VECTOR(3072), INTEGER, TEXT, UUID[], UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.match_document_chunks(VECTOR(3072), INTEGER, TEXT, UUID[], UUID, TEXT) TO authenticated, service_role;
