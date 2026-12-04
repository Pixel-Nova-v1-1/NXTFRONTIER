"""Supabase client and direct async Postgres helpers for Nova Study."""

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Optional

import psycopg
from psycopg.rows import dict_row
from supabase import Client, create_client

from nova_study.config import (
    SUPABASE_ANON_KEY,
    SUPABASE_DB_URL,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
)
from nova_study.exceptions import ConfigurationError, DatabaseOperationError

_client_cache: dict[bool, Client] = {}


def _resolve_supabase_credentials(use_service_role: bool = True) -> tuple[str, str]:
    url = os.environ.get("SUPABASE_URL", "").strip() or SUPABASE_URL
    if not url:
        raise ConfigurationError("SUPABASE_URL is not configured.")

    if use_service_role:
        key = (
            os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
            or SUPABASE_SERVICE_ROLE_KEY
            or os.environ.get("SUPABASE_ANON_KEY", "").strip()
            or SUPABASE_ANON_KEY
        )
    else:
        key = os.environ.get("SUPABASE_ANON_KEY", "").strip() or SUPABASE_ANON_KEY

    if not key:
        raise ConfigurationError(
            "SUPABASE_SERVICE_ROLE_KEY or SUPABASE_ANON_KEY is not configured."
        )
    return url, key


def get_supabase_client(use_service_role: bool = True) -> Client:
    """Return a cached Supabase client (defaults to service-role key for full CRUD)."""
    if use_service_role not in _client_cache:
        url, key = _resolve_supabase_credentials(use_service_role=use_service_role)
        _client_cache[use_service_role] = create_client(url, key)
    return _client_cache[use_service_role]


def get_supabase_db_url() -> str:
    """Resolve the direct Postgres connection string for Supabase."""
    db_url = os.environ.get("SUPABASE_DB_URL", "").strip() or SUPABASE_DB_URL
    if not db_url:
        raise ConfigurationError("SUPABASE_DB_URL is not configured.")
    return db_url


def _is_proactor_loop() -> bool:
    """Return True when running inside Windows ProactorEventLoop (unsupported by psycopg async)."""
    if sys.platform != "win32":
        return False
    try:
        return isinstance(asyncio.get_running_loop(), asyncio.ProactorEventLoop)
    except RuntimeError:
        return False


def _sync_query(
    sql: str,
    params: tuple[Any, ...] | dict[str, Any],
    mode: str,
) -> Any:
    with psycopg.connect(get_supabase_db_url(), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if mode == "all":
                return [dict(row) for row in cur.fetchall()]
            if mode == "one":
                row = cur.fetchone()
                return dict(row) if row is not None else None
            rowcount = cur.rowcount
        conn.commit()
        return rowcount


@asynccontextmanager
async def supabase_db_connection() -> AsyncIterator[psycopg.AsyncConnection[dict[str, Any]]]:
    """Open an async Postgres connection to Supabase using SUPABASE_DB_URL."""
    conn = await psycopg.AsyncConnection.connect(
        get_supabase_db_url(),
        row_factory=dict_row,
    )
    try:
        yield conn
    finally:
        await conn.close()


async def supabase_fetch_all(
    sql: str, params: tuple[Any, ...] | dict[str, Any] = ()
) -> list[dict[str, Any]]:
    """Execute a SELECT query against Supabase Postgres and return all rows."""
    try:
        if _is_proactor_loop():
            return await asyncio.to_thread(_sync_query, sql, params, "all")
        async with supabase_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)
                rows = await cur.fetchall()
                return [dict(row) for row in rows]
    except ConfigurationError:
        raise
    except Exception as exc:
        raise DatabaseOperationError(f"Supabase query failed: {exc}") from exc


async def supabase_fetch_one(
    sql: str, params: tuple[Any, ...] | dict[str, Any] = ()
) -> Optional[dict[str, Any]]:
    """Execute a SELECT query against Supabase Postgres and return the first row or None."""
    try:
        if _is_proactor_loop():
            return await asyncio.to_thread(_sync_query, sql, params, "one")
        async with supabase_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)
                row = await cur.fetchone()
                return dict(row) if row is not None else None
    except ConfigurationError:
        raise
    except Exception as exc:
        raise DatabaseOperationError(f"Supabase query failed: {exc}") from exc


async def supabase_execute(
    sql: str, params: tuple[Any, ...] | dict[str, Any] = ()
) -> int:
    """Execute a write/DDL statement against Supabase Postgres and commit."""
    try:
        if _is_proactor_loop():
            return await asyncio.to_thread(_sync_query, sql, params, "exec")
        async with supabase_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)
                rowcount = cur.rowcount
            await conn.commit()
            return rowcount
    except ConfigurationError:
        raise
    except Exception as exc:
        raise DatabaseOperationError(f"Supabase write failed: {exc}") from exc
