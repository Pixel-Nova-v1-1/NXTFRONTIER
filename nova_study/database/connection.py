"""Dual-backend async repository helpers (Supabase PostgreSQL primary, SQLite fallback for offline tests)."""

import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Optional

import aiosqlite

from nova_study.ai.security import redact_secrets
from nova_study.config import DATABASE_PATH, DEFAULT_USER_ID
from nova_study.exceptions import DatabaseOperationError


def get_active_user_id() -> str:
    """Return request-scoped authenticated user UUID (Supabase mode) or DEFAULT_USER_ID (SQLite test mode)."""
    try:
        from services.supabase.auth import ACTIVE_USER_ID

        return ACTIVE_USER_ID.get()
    except Exception:
        return DEFAULT_USER_ID


def _use_postgres() -> bool:
    """Use Supabase PostgreSQL when SUPABASE_DB_URL and SUPABASE_URL are configured (unless explicitly bypassed)."""
    if os.environ.get("NOVA_STUDY_FORCE_SQLITE", "").strip().lower() in ("1", "true", "yes"):
        return False
    db_url = os.environ.get("SUPABASE_DB_URL", "").strip()
    supa_url = os.environ.get("SUPABASE_URL", "").strip()
    return bool(db_url and supa_url and not db_url.lower().startswith("your_"))


def get_db_path() -> str:
    """Resolve active SQLite database path (respecting runtime env overrides in tests)."""
    env_path = os.environ.get("DATABASE_PATH", "").strip()
    path = env_path or DATABASE_PATH
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def now_iso() -> str:
    """Return current UTC ISO-8601 timestamp."""
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    """Generate a compact readable unique ID with a domain prefix."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, datetime):
            out[k] = v.isoformat()
        elif isinstance(v, uuid.UUID):
            out[k] = str(v)
        else:
            out[k] = v
    return out


_USER_ID_TABLES = ("concepts", "concept_dependencies", "quizzes", "quiz_questions", "quiz_answers")


def _translate_sql_for_postgres(
    sql: str,
    params: tuple[Any, ...] | list[Any],
) -> tuple[str, tuple[Any, ...]]:
    """Translate legacy SQLite SQL statements cleanly to the Supabase PostgreSQL schema."""
    s = sql.strip()
    p_list = list(params)

    # Ignore SQLite FTS virtual table writes/deletes when running on PostgreSQL
    if "chunks_fts" in s:
        return "SELECT 1 WHERE FALSE", ()

    # Map renamed tables and columns cleanly
    replacements = (
        (r"\bstudy_materials\b", "documents"),
        (r"\bextracted_chunks\b", "document_chunks"),
        (r"\bconcept_prerequisites\b", "concept_dependencies"),
        (r"\bstudent_mastery\b", "learner_mastery"),
        (r"\bquestions\b", "quiz_questions"),
        (r"\bassessment_attempts\b", "quiz_attempts"),
        (r"\bstudent_answers\b", "quiz_answers"),
        (r"\blearning_sessions\b", "learning_history"),
        (r"\busers\b", "learner_profiles"),
        (r"\bsource_material_id\b", "source_document_id"),
        (r"\bmaterial_id\b", "document_id"),
        (r"\bprocessing_status\b", "status"),
        (r"\bprocessing_error\b", "error_message"),
        (r"\bfile_name\b", "original_filename"),
    )
    for pat, repl in replacements:
        s = re.sub(pat, repl, s)

    # learner_profiles uses user_id as primary key instead of id
    if "learner_profiles" in s:
        s = re.sub(r"\bWHERE\s+id\s*=", "WHERE user_id =", s, flags=re.IGNORECASE)
        s = re.sub(
            r"SELECT\s+\*\s+FROM\s+learner_profiles",
            "SELECT user_id AS id, name, email, study_goal, preferred_difficulty, daily_target_minutes, created_at, updated_at FROM learner_profiles",
            s,
            flags=re.IGNORECASE,
        )

    # PostgreSQL requires ::numeric for ROUND(double precision, integer)
    s = re.sub(
        r"ROUND\((AVG\([^)]+\)\s*(?:\*\s*100)?),\s*1\)",
        r"ROUND((\1)::numeric, 1)",
        s,
        flags=re.IGNORECASE,
    )

    # SQLite UPSERT translations
    if re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", s, flags=re.IGNORECASE):
        s = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", s, flags=re.IGNORECASE)
        s = s.rstrip(";") + " ON CONFLICT DO NOTHING"

    if re.search(r"INSERT\s+OR\s+REPLACE\s+INTO\s+ai_response_cache", s, flags=re.IGNORECASE):
        s = re.sub(r"INSERT\s+OR\s+REPLACE\s+INTO", "INSERT INTO", s, flags=re.IGNORECASE)
        s = (
            s.rstrip(";")
            + " ON CONFLICT (cache_key) DO UPDATE SET kind = EXCLUDED.kind, "
            "payload_json = EXCLUDED.payload_json, expires_at = EXCLUDED.expires_at, created_at = EXCLUDED.created_at"
        )

    # Ensure user_id is populated on inserts into newly user-scoped tables
    m_ins = re.match(
        r"^\s*INSERT\s+INTO\s+(?:public\.)?(" + "|".join(_USER_ID_TABLES) + r")\s*\(([^)]+)\)\s*VALUES\s*\(([^)]+)\)(.*)$",
        s,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m_ins:
        tbl, cols_raw, vals_raw, tail = m_ins.groups()
        cols = [c.strip() for c in cols_raw.split(",")]
        if "user_id" not in [c.lower() for c in cols]:
            s = f"INSERT INTO {tbl} (user_id, {cols_raw}) VALUES (?, {vals_raw}){tail}"
            p_list.insert(0, get_active_user_id())

    # Convert '?' placeholders to psycopg '%s'
    s = s.replace("?", "%s")
    return s, tuple(p_list)


@asynccontextmanager
async def db_connection() -> AsyncIterator[aiosqlite.Connection]:
    """Open an async SQLite connection configured with WAL and foreign keys."""
    conn = await aiosqlite.connect(get_db_path(), timeout=30.0)
    conn.row_factory = aiosqlite.Row
    try:
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")
        await conn.execute("PRAGMA busy_timeout=5000;")
        yield conn
    finally:
        await conn.close()


async def db_fetch_all(
    sql: str, params: tuple[Any, ...] | dict[str, Any] = ()
) -> list[dict[str, Any]]:
    """Execute a SELECT query and return all rows as dictionaries."""
    if _use_postgres():
        try:
            from services.supabase.client import get_pg_pool

            p_tuple = tuple(params.values()) if isinstance(params, dict) else tuple(params)
            pg_sql, pg_params = _translate_sql_for_postgres(sql, p_tuple)
            pool = await get_pg_pool()
            async with pool.connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(pg_sql, pg_params)
                    pg_rows: list[Any] = await cur.fetchall()
                    return [_serialize_pg_row(dict(r)) for r in pg_rows]
        except Exception as exc:
            raise DatabaseOperationError(f"PostgreSQL query failed: {redact_secrets(exc)}") from exc

    try:
        async with db_connection() as conn:
            cursor = await conn.execute(sql, params)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception as exc:
        raise DatabaseOperationError(f"Database query failed: {exc}") from exc


async def db_fetch_one(
    sql: str, params: tuple[Any, ...] | dict[str, Any] = ()
) -> Optional[dict[str, Any]]:
    """Execute a SELECT query and return the first row or None."""
    if _use_postgres():
        try:
            from services.supabase.client import get_pg_pool

            p_tuple = tuple(params.values()) if isinstance(params, dict) else tuple(params)
            pg_sql, pg_params = _translate_sql_for_postgres(sql, p_tuple)
            pool = await get_pg_pool()
            async with pool.connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(pg_sql, pg_params)
                    pg_row: Any = await cur.fetchone()
                    return _serialize_pg_row(dict(pg_row)) if pg_row is not None else None
        except Exception as exc:
            raise DatabaseOperationError(f"PostgreSQL query failed: {redact_secrets(exc)}") from exc

    try:
        async with db_connection() as conn:
            cursor = await conn.execute(sql, params)
            row = await cursor.fetchone()
            return dict(row) if row is not None else None
    except Exception as exc:
        raise DatabaseOperationError(f"Database query failed: {exc}") from exc


async def db_execute(
    sql: str, params: tuple[Any, ...] | dict[str, Any] = ()
) -> int:
    """Execute a write statement and commit."""
    if _use_postgres():
        try:
            from services.supabase.client import get_pg_pool

            p_tuple = tuple(params.values()) if isinstance(params, dict) else tuple(params)
            pg_sql, pg_params = _translate_sql_for_postgres(sql, p_tuple)
            if pg_sql == "SELECT 1 WHERE FALSE":
                return 0
            pool = await get_pg_pool()
            async with pool.connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(pg_sql, pg_params)
                    rc = cur.rowcount
                await conn.commit()
                return rc if rc is not None and rc >= 0 else 0
        except Exception as exc:
            raise DatabaseOperationError(f"PostgreSQL write failed: {redact_secrets(exc)}") from exc

    try:
        async with db_connection() as conn:
            cursor = await conn.execute(sql, params)
            await conn.commit()
            return cursor.rowcount
    except Exception as exc:
        raise DatabaseOperationError(f"Database write failed: {exc}") from exc


async def db_executemany(
    sql: str, param_seq: Iterable[tuple[Any, ...] | dict[str, Any]]
) -> None:
    """Execute a batched write statement inside one transaction."""
    items = list(param_seq)
    if not items:
        return
    if _use_postgres():
        try:
            from services.supabase.client import get_pg_pool

            translated_pairs = [
                _translate_sql_for_postgres(
                    sql, tuple(item.values()) if isinstance(item, dict) else tuple(item)
                )
                for item in items
            ]
            pg_sql = translated_pairs[0][0]
            if pg_sql == "SELECT 1 WHERE FALSE":
                return
            pool = await get_pg_pool()
            async with pool.connection() as conn:
                async with conn.cursor() as cur:
                    await cur.executemany(pg_sql, [p for _, p in translated_pairs])
                await conn.commit()
            return
        except Exception as exc:
            raise DatabaseOperationError(f"PostgreSQL batch write failed: {redact_secrets(exc)}") from exc

    try:
        async with db_connection() as conn:
            await conn.executemany(sql, items)
            await conn.commit()
    except Exception as exc:
        raise DatabaseOperationError(f"Database batch write failed: {exc}") from exc
