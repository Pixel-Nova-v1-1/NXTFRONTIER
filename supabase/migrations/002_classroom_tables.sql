-- =============================================================================
-- Nova Study — Google Classroom Support Tables (Supabase PostgreSQL)
-- Safe additive migration for Classroom OAuth tokens, states, and imports.
-- =============================================================================

CREATE TABLE IF NOT EXISTS public.classroom_tokens (
    id TEXT PRIMARY KEY,
    encrypted_token TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
ALTER TABLE public.classroom_tokens ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS classroom_tokens_own ON public.classroom_tokens;
CREATE POLICY classroom_tokens_own ON public.classroom_tokens
    FOR ALL
    USING (auth.uid()::text = id)
    WITH CHECK (auth.uid()::text = id);

CREATE TABLE IF NOT EXISTS public.classroom_oauth_states (
    state_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
ALTER TABLE public.classroom_oauth_states ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.classroom_imports (
    course_id TEXT NOT NULL,
    coursework_id TEXT NOT NULL,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    document_id UUID NOT NULL UNIQUE REFERENCES public.documents(id) ON DELETE CASCADE,
    imported_at TEXT NOT NULL,
    PRIMARY KEY (coursework_id, subject_id)
);
ALTER TABLE public.classroom_imports ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS classroom_imports_own ON public.classroom_imports;
CREATE POLICY classroom_imports_own ON public.classroom_imports
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM public.subjects s
            WHERE s.id = classroom_imports.subject_id AND s.user_id = auth.uid()
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.subjects s
            WHERE s.id = classroom_imports.subject_id AND s.user_id = auth.uid()
        )
    );

CREATE TABLE IF NOT EXISTS public.classroom_import_attachments (
    coursework_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    drive_file_id TEXT NOT NULL,
    document_id UUID NOT NULL UNIQUE REFERENCES public.documents(id) ON DELETE CASCADE,
    PRIMARY KEY (coursework_id, subject_id, drive_file_id),
    FOREIGN KEY (coursework_id, subject_id)
        REFERENCES public.classroom_imports(coursework_id, subject_id) ON DELETE CASCADE
);
ALTER TABLE public.classroom_import_attachments ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS classroom_import_attachments_own ON public.classroom_import_attachments;
CREATE POLICY classroom_import_attachments_own ON public.classroom_import_attachments
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM public.subjects s
            WHERE s.id = classroom_import_attachments.subject_id AND s.user_id = auth.uid()
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.subjects s
            WHERE s.id = classroom_import_attachments.subject_id AND s.user_id = auth.uid()
        )
    );
