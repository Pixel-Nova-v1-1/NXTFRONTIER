"""Versioned idempotent SQLite migrations for Nova Study."""

from loguru import logger

from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import db_connection, now_iso

MIGRATION_1_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT,
    study_goal TEXT NOT NULL DEFAULT 'Build deep mastery across all subjects',
    preferred_difficulty TEXT NOT NULL DEFAULT 'medium',
    daily_target_minutes INTEGER NOT NULL DEFAULT 30,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    color_token TEXT NOT NULL DEFAULT 'fern',
    exam_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS study_materials (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    title TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_path TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 0,
    processing_status TEXT NOT NULL DEFAULT 'pending',
    processing_error TEXT,
    extracted_text TEXT,
    content_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS extracted_chunks (
    id TEXT PRIMARY KEY,
    material_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    page_number INTEGER,
    slide_number INTEGER,
    section_title TEXT,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    embedding_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    subject_id UNINDEXED,
    material_id UNINDEXED,
    content,
    section_title
);

CREATE TABLE IF NOT EXISTS concepts (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    difficulty TEXT NOT NULL DEFAULT 'medium',
    source_material_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    FOREIGN KEY (source_material_id) REFERENCES study_materials(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS concept_prerequisites (
    id TEXT PRIMARY KEY,
    concept_id TEXT NOT NULL,
    prerequisite_concept_id TEXT NOT NULL,
    strength TEXT NOT NULL DEFAULT 'required',
    created_at TEXT NOT NULL,
    UNIQUE(concept_id, prerequisite_concept_id),
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE CASCADE,
    FOREIGN KEY (prerequisite_concept_id) REFERENCES concepts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS student_mastery (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    concept_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    attempts_count INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    incorrect_count INTEGER NOT NULL DEFAULT 0,
    accuracy REAL NOT NULL DEFAULT 0.0,
    mastery_score REAL NOT NULL DEFAULT 0.0,
    mastery_level TEXT NOT NULL DEFAULT 'not_started',
    current_difficulty TEXT NOT NULL DEFAULT 'easy',
    repeated_mistakes_count INTEGER NOT NULL DEFAULT 0,
    last_studied_at TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, concept_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quizzes (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    material_id TEXT,
    concept_id TEXT,
    title TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    question_count INTEGER NOT NULL DEFAULT 5,
    question_types_json TEXT NOT NULL DEFAULT '["mcq","true_false"]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    quiz_id TEXT NOT NULL,
    concept_id TEXT,
    material_id TEXT,
    question_type TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    prompt TEXT NOT NULL,
    options_json TEXT,
    correct_answer TEXT NOT NULL,
    explanation TEXT NOT NULL,
    source_reference TEXT,
    question_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE SET NULL,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS assessment_attempts (
    id TEXT PRIMARY KEY,
    quiz_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    subject_id TEXT NOT NULL,
    total_questions INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    score_percent REAL NOT NULL DEFAULT 0.0,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    time_taken_seconds INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'completed',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS student_answers (
    id TEXT PRIMARY KEY,
    attempt_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    concept_id TEXT,
    student_answer TEXT NOT NULL,
    is_correct INTEGER NOT NULL DEFAULT 0,
    score REAL NOT NULL DEFAULT 0.0,
    ai_feedback TEXT,
    mistake_type TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (attempt_id) REFERENCES assessment_attempts(id) ON DELETE CASCADE,
    FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS mistake_records (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    concept_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    question_id TEXT,
    attempt_id TEXT,
    mistake_category TEXT NOT NULL DEFAULT 'conceptual_gap',
    misconception_summary TEXT NOT NULL,
    occurrence_count INTEGER NOT NULL DEFAULT 1,
    resolved INTEGER NOT NULL DEFAULT 0,
    last_seen_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS learning_recommendations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    subject_id TEXT NOT NULL,
    concept_id TEXT,
    activity_type TEXT NOT NULL,
    title TEXT NOT NULL,
    reason TEXT NOT NULL,
    priority_score REAL NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'pending',
    completed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS learning_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    subject_id TEXT,
    material_id TEXT,
    session_type TEXT NOT NULL DEFAULT 'tutor',
    title TEXT NOT NULL,
    messages_json TEXT NOT NULL DEFAULT '[]',
    explanation_depth TEXT NOT NULL DEFAULT 'standard',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS agent_execution_logs (
    id TEXT PRIMARY KEY,
    session_id TEXT,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    user_query TEXT NOT NULL,
    intent TEXT NOT NULL DEFAULT 'tutor_query',
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    tool_count INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'success',
    error_message TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_response_cache (
    cache_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_materials_subject ON study_materials(subject_id);
CREATE INDEX IF NOT EXISTS idx_chunks_material ON extracted_chunks(material_id);
CREATE INDEX IF NOT EXISTS idx_chunks_subject ON extracted_chunks(subject_id);
CREATE INDEX IF NOT EXISTS idx_concepts_subject ON concepts(subject_id);
CREATE INDEX IF NOT EXISTS idx_mastery_subject ON student_mastery(subject_id);
CREATE INDEX IF NOT EXISTS idx_attempts_subject ON assessment_attempts(subject_id);
CREATE INDEX IF NOT EXISTS idx_mistakes_concept ON mistake_records(concept_id);
CREATE INDEX IF NOT EXISTS idx_recs_user_status ON learning_recommendations(user_id, status);
"""

MIGRATION_2_SQL = """
CREATE TABLE IF NOT EXISTS ai_usage_logs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    task TEXT NOT NULL,
    request_timestamp TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    success INTEGER NOT NULL DEFAULT 1,
    cached INTEGER NOT NULL DEFAULT 0,
    fallback_reason TEXT,
    escalation_reason TEXT,
    estimated_cost_usd REAL,
    error_type TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_usage_provider_ts ON ai_usage_logs(provider, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_usage_task ON ai_usage_logs(task);
"""

MIGRATION_3_SQL = """
ALTER TABLE study_materials ADD COLUMN raw_extracted_text TEXT;
ALTER TABLE study_materials ADD COLUMN extraction_metadata_json TEXT;
ALTER TABLE study_materials ADD COLUMN extraction_method TEXT;
ALTER TABLE study_materials ADD COLUMN flagged_for_review INTEGER NOT NULL DEFAULT 0;
"""

MIGRATION_4_SQL = """
<<<<<<< Updated upstream
CREATE TABLE IF NOT EXISTS mind_maps (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'student_default',
    subject_id TEXT NOT NULL,
    material_id TEXT,
    title TEXT NOT NULL,
    focus_topic TEXT,
    root_node_json TEXT NOT NULL,
    node_count INTEGER NOT NULL DEFAULT 1,
    source_summary TEXT,
    provider TEXT,
    model TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_mind_maps_subject ON mind_maps(subject_id, updated_at);
=======
CREATE TABLE IF NOT EXISTS classroom_tokens (
    id TEXT PRIMARY KEY CHECK (id = 'default'),
    encrypted_token TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS classroom_oauth_states (
    state_hash TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS classroom_imports (
    course_id TEXT NOT NULL,
    coursework_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    material_id TEXT NOT NULL UNIQUE,
    imported_at TEXT NOT NULL,
    PRIMARY KEY (coursework_id, subject_id),
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE CASCADE
);
"""

MIGRATION_5_SQL = """
CREATE TABLE IF NOT EXISTS classroom_import_attachments (
    coursework_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    drive_file_id TEXT NOT NULL,
    material_id TEXT NOT NULL UNIQUE,
    PRIMARY KEY (coursework_id, subject_id, drive_file_id),
    FOREIGN KEY (coursework_id, subject_id)
        REFERENCES classroom_imports(coursework_id, subject_id) ON DELETE CASCADE,
    FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE CASCADE
);
>>>>>>> Stashed changes
"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, MIGRATION_1_SQL),
    (2, MIGRATION_2_SQL),
    (3, MIGRATION_3_SQL),
    (4, MIGRATION_4_SQL),
<<<<<<< Updated upstream
=======
    (5, MIGRATION_5_SQL),
>>>>>>> Stashed changes
]


async def run_migrations() -> int:
    """Apply all pending SQLite schema migrations safely without dropping data."""
    async with db_connection() as conn:
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );
            """
        )
        cursor = await conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations")
        row = await cursor.fetchone()
        current_version = int(row["v"]) if row else 0

        for version, sql in MIGRATIONS:
            if version > current_version:
                logger.info(f"Applying Nova Study SQLite migration v{version}...")
                await conn.executescript(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, now_iso()),
                )
                await conn.commit()
                current_version = version

        # Ensure default student profile exists without overwriting any edited user row
        now = now_iso()
        await conn.execute(
            """
            INSERT OR IGNORE INTO users (
                id, name, email, study_goal, preferred_difficulty,
                daily_target_minutes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                DEFAULT_USER_ID,
                "Student",
                None,
                "Build deep understanding and close weak concept gaps",
                "medium",
                30,
                now,
                now,
            ),
        )
        await conn.commit()
        return current_version
