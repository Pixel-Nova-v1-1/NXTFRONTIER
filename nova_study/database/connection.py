"""Async SQLite repository helpers for Nova Study."""

import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Optional

import aiosqlite

from nova_study.config import DATABASE_PATH
from nova_study.exceptions import DatabaseOperationError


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
    try:
        async with db_connection() as conn:
            await conn.executemany(sql, list(param_seq))
            await conn.commit()
    except Exception as exc:
        raise DatabaseOperationError(f"Database batch write failed: {exc}") from exc
