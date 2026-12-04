"""Supabase clients, configuration validation, and cross-platform PostgreSQL pool."""

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Iterable, Optional

from loguru import logger
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from nova_study import config as cfg
from nova_study.ai.security import redact_secrets
from nova_study.exceptions import ConfigurationError
from supabase import Client, create_client

_ADMIN_CLIENT: Optional[Client] = None
_ANON_CLIENT: Optional[Client] = None
_PG_POOL: Optional["AsyncCompatPgPool"] = None


class _CompatAsyncCursor:
    """Async cursor facade backed by psycopg sync cursor via asyncio.to_thread (ProactorEventLoop-safe)."""

    def __init__(self, sync_cur: Any) -> None:
        self._cur = sync_cur

    @property
    def rowcount(self) -> int:
        return int(self._cur.rowcount)

    async def execute(self, sql: str, params: Any = None) -> None:
        await asyncio.to_thread(self._cur.execute, sql, params)

    async def executemany(self, sql: str, params_seq: Iterable[Any]) -> None:
        await asyncio.to_thread(self._cur.executemany, sql, list(params_seq))

    async def fetchall(self) -> list[dict[str, Any]]:
        rows = await asyncio.to_thread(self._cur.fetchall)
        return list(rows)

    async def fetchone(self) -> Optional[dict[str, Any]]:
        return await asyncio.to_thread(self._cur.fetchone)


class _CompatAsyncConnection:
    """Async connection facade backed by psycopg sync connection."""

    def __init__(self, sync_conn: Any) -> None:
        self._conn = sync_conn

    @asynccontextmanager
    async def cursor(self) -> AsyncIterator[_CompatAsyncCursor]:
        sync_cur = await asyncio.to_thread(self._conn.cursor)
        try:
            yield _CompatAsyncCursor(sync_cur)
        finally:
            await asyncio.to_thread(sync_cur.close)

    async def commit(self) -> None:
        await asyncio.to_thread(self._conn.commit)

    async def rollback(self) -> None:
        await asyncio.to_thread(self._conn.rollback)


class AsyncCompatPgPool:
    """Thread-safe ConnectionPool with async context manager compatible with Windows ProactorEventLoop & uvloop."""

    def __init__(self, dsn: str) -> None:
        self._pool: ConnectionPool[Any] = ConnectionPool(
            conninfo=dsn,
            min_size=1,
            max_size=10,
            timeout=15.0,
            open=False,
            kwargs={"row_factory": dict_row, "autocommit": False, "prepare_threshold": None},
        )

    async def open(self) -> None:
        await asyncio.to_thread(self._pool.open, True, 15.0)

    async def close(self) -> None:
        await asyncio.to_thread(self._pool.close)

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[_CompatAsyncConnection]:
        sync_conn = await asyncio.to_thread(self._pool.getconn, 15.0)
        try:
            yield _CompatAsyncConnection(sync_conn)
        except Exception:
            await asyncio.to_thread(sync_conn.rollback)
            raise
        finally:
            try:
                if getattr(sync_conn.info, "transaction_status", 0) != 0:
                    await asyncio.to_thread(sync_conn.rollback)
            except Exception:
                pass
            await asyncio.to_thread(self._pool.putconn, sync_conn)


def get_supabase_url() -> str:
    return os.environ.get("SUPABASE_URL", "").strip().rstrip("/") or cfg.SUPABASE_URL


def get_supabase_anon_key() -> str:
    return os.environ.get("SUPABASE_ANON_KEY", "").strip() or cfg.SUPABASE_ANON_KEY


def get_supabase_service_key() -> str:
    return os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip() or cfg.SUPABASE_SERVICE_ROLE_KEY


def get_supabase_db_url() -> str:
    return os.environ.get("SUPABASE_DB_URL", "").strip() or cfg.SUPABASE_DB_URL


def get_storage_bucket() -> str:
    return (
        os.environ.get("SUPABASE_STORAGE_BUCKET", "").strip()
        or cfg.SUPABASE_STORAGE_BUCKET
        or "user-documents"
    )


def _is_real_value(val: str) -> bool:
    cleaned = (val or "").strip()
    if len(cleaned) < 8:
        return False
    low = cleaned.lower()
    return not any(p in low for p in ("your_", "your-", "placeholder", "change-me", "<insert"))


def is_supabase_auth_configured() -> bool:
    return _is_real_value(get_supabase_url()) and _is_real_value(get_supabase_anon_key())


def is_supabase_configured() -> bool:
    return (
        is_supabase_auth_configured()
        and _is_real_value(get_supabase_service_key())
        and _is_real_value(get_supabase_db_url())
    )


def validate_supabase_configuration() -> dict[str, bool]:
    """Validate Supabase configuration without logging or exposing credentials."""
    url = get_supabase_url()
    anon = get_supabase_anon_key()
    svc = get_supabase_service_key()
    db_url = get_supabase_db_url()

    any_set = any(bool(v) for v in (url, anon, svc, db_url))
    if not any_set:
        return {"configured": False, "auth": False, "storage": False, "database": False}

    if url and not url.startswith("https://"):
        raise ConfigurationError("SUPABASE_URL must be a valid https:// project URL.")
    if db_url and not db_url.startswith(("postgresql://", "postgres://")):
        raise ConfigurationError("SUPABASE_DB_URL must be a valid postgresql:// connection string.")

    return {
        "configured": is_supabase_configured(),
        "auth": is_supabase_auth_configured(),
        "storage": is_supabase_auth_configured() and _is_real_value(svc),
        "database": _is_real_value(db_url),
    }


def get_supabase_admin_client() -> Client:
    """Return privileged backend-only Supabase client using service-role key."""
    global _ADMIN_CLIENT
    url = get_supabase_url()
    svc = get_supabase_service_key()
    if not _is_real_value(url) or not _is_real_value(svc):
        raise ConfigurationError("Supabase backend credentials are not configured.")
    if _ADMIN_CLIENT is None:
        _ADMIN_CLIENT = create_client(url, svc)
    return _ADMIN_CLIENT


def get_supabase_anon_client() -> Client:
    """Return publishable Supabase client (used for user-scoped auth operations)."""
    global _ANON_CLIENT
    url = get_supabase_url()
    anon = get_supabase_anon_key()
    if not _is_real_value(url) or not _is_real_value(anon):
        raise ConfigurationError("Supabase publishable credentials are not configured.")
    if _ANON_CLIENT is None:
        _ANON_CLIENT = create_client(url, anon)
    return _ANON_CLIENT


async def get_pg_pool() -> AsyncCompatPgPool:
    """Return shared PostgreSQL connection pool for Supabase."""
    global _PG_POOL
    if _PG_POOL is None:
        dsn = get_supabase_db_url()
        if not _is_real_value(dsn):
            raise ConfigurationError("SUPABASE_DB_URL is not configured.")
        pool = AsyncCompatPgPool(dsn)
        await pool.open()
        _PG_POOL = pool
        logger.info("Supabase PostgreSQL connection pool ready")
    return _PG_POOL


async def close_pg_pool() -> None:
    global _PG_POOL
    if _PG_POOL is not None:
        try:
            await _PG_POOL.close()
        except Exception as exc:
            logger.warning(f"Error closing Supabase PG pool: {redact_secrets(exc)}")
        finally:
            _PG_POOL = None


def reset_supabase_clients() -> None:
    global _ADMIN_CLIENT, _ANON_CLIENT
    _ADMIN_CLIENT = None
    _ANON_CLIENT = None
