"""Provider usage tracking, response caching, request deduplication, rate limiters, and circuit breakers."""

import asyncio
import hashlib
import json
import os
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.database.connection import (
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import AuthenticationError, QuotaExhaustedError, RateLimitError


@dataclass
class CircuitState:
    failures: int = 0
    opened_until: float = 0.0
    last_reason: Optional[str] = None


class ProviderCircuitBreaker:
    """Per-provider circuit breaker preventing repeated calls to degraded or quota-exhausted APIs."""

    def __init__(self, failure_threshold: int = 3, recovery_seconds: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._states: dict[str, CircuitState] = {}

    def is_open(self, provider: str) -> tuple[bool, Optional[str]]:
        state = self._states.get(provider)
        if not state:
            return False, None
        now = time.monotonic()
        if state.opened_until > now:
            return True, state.last_reason
        return False, None

    def record_success(self, provider: str) -> None:
        if provider in self._states:
            self._states[provider] = CircuitState()

    def record_failure(self, provider: str, exc: BaseException, reason: str) -> None:
        state = self._states.setdefault(provider, CircuitState())
        state.failures += 1
        state.last_reason = reason
        now = time.monotonic()

        # Immediate trip on auth error or hard quota exhaustion; threshold trip on transient errors
        if isinstance(exc, (AuthenticationError, QuotaExhaustedError)):
            state.opened_until = now + max(self.recovery_seconds, 120.0)
            logger.warning(f"Circuit breaker OPEN for {provider} (immediate: {type(exc).__name__})")
        elif state.failures >= self.failure_threshold:
            state.opened_until = now + self.recovery_seconds
            logger.warning(f"Circuit breaker OPEN for {provider} after {state.failures} consecutive failures")

    def snapshot(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        out: dict[str, dict[str, Any]] = {}
        for prov, st in self._states.items():
            is_open = st.opened_until > now
            out[prov] = {
                "open": is_open,
                "consecutive_failures": st.failures,
                "cooldown_remaining_seconds": max(0, int(st.opened_until - now)) if is_open else 0,
                "last_reason": st.last_reason,
            }
        return out

    def reset(self) -> None:
        self._states.clear()


class SlidingWindowRateLimiter:
    """Lightweight in-memory sliding-window RPM limiter for users and providers."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}

    def check_and_record(self, key: str, max_rpm: int) -> None:
        if max_rpm <= 0:
            return
        now = time.monotonic()
        window_start = now - 60.0
        q = self._buckets.setdefault(key, deque())
        while q and q[0] < window_start:
            q.popleft()
        if len(q) >= max_rpm:
            raise RateLimitError(f"Rate limit exceeded ({max_rpm} requests/minute). Please wait a moment.")
        q.append(now)

    def reset(self) -> None:
        self._buckets.clear()


circuit_breaker = ProviderCircuitBreaker()
rate_limiter = SlidingWindowRateLimiter()
_inflight_requests: dict[str, asyncio.Future[Any]] = {}


def is_caching_enabled() -> bool:
    raw = os.environ.get("AI_ENABLE_CACHING", "")
    if raw.strip():
        return raw.strip().lower() not in ("0", "false", "no")
    return cfg.AI_ENABLE_CACHING


def is_usage_tracking_enabled() -> bool:
    raw = os.environ.get("AI_ENABLE_USAGE_TRACKING", "")
    if raw.strip():
        return raw.strip().lower() not in ("0", "false", "no")
    return cfg.AI_ENABLE_USAGE_TRACKING


def build_cache_key(kind: str, task: str, payload: str) -> str:
    digest = hashlib.sha256(f"{kind}:{task}:{payload}".encode("utf-8")).hexdigest()
    return f"{kind}:{digest}"


async def get_cached_payload(cache_key: str) -> Optional[Any]:
    if not is_caching_enabled():
        return None
    try:
        row = await db_fetch_one(
            "SELECT payload_json, expires_at FROM ai_response_cache WHERE cache_key = ?",
            (cache_key,),
        )
        if not row:
            return None
        expires = datetime.fromisoformat(row["expires_at"])
        if expires < datetime.now(timezone.utc):
            return None
        return json.loads(row["payload_json"])
    except Exception:
        return None


async def set_cached_payload(cache_key: str, kind: str, payload: Any, ttl_hours: int = 12) -> None:
    if not is_caching_enabled():
        return
    try:
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(hours=ttl_hours)).isoformat()
        await db_execute(
            """
            INSERT OR REPLACE INTO ai_response_cache (cache_key, kind, payload_json, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cache_key, kind, json.dumps(payload), expires, now.isoformat()),
        )
    except Exception as exc:
        logger.debug(f"Skipping AI response cache write: {exc}")


async def deduplicated_call(dedupe_key: str, coro_factory: Callable[[], Awaitable[Any]]) -> Any:
    """Coalesce identical concurrent in-flight AI requests so duplicate calls are not sent."""
    existing = _inflight_requests.get(dedupe_key)
    if existing is not None and not existing.done():
        return await asyncio.shield(existing)

    loop = asyncio.get_running_loop()
    fut: asyncio.Future[Any] = loop.create_future()
    _inflight_requests[dedupe_key] = fut
    try:
        result = await coro_factory()
        if not fut.done():
            fut.set_result(result)
        return result
    except BaseException as exc:
        if not fut.done():
            fut.set_exception(exc)
            # The caller receives the exception below even when no duplicate is waiting.
            fut.exception()
        raise
    finally:
        _inflight_requests.pop(dedupe_key, None)


async def record_usage(
    *,
    provider: str,
    model: str,
    task: str,
    latency_ms: int,
    success: bool,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    cached: bool = False,
    fallback_reason: Optional[str] = None,
    escalation_reason: Optional[str] = None,
    estimated_cost_usd: Optional[float] = None,
    error_type: Optional[str] = None,
    user_id: Optional[str] = None,
) -> None:
    """Persist provider usage telemetry without ever inventing token or cost numbers."""
    if not is_usage_tracking_enabled():
        return
    user_id = user_id or get_active_user_id()
    try:
        ts = now_iso()
        await db_execute(
            """
            INSERT INTO ai_usage_logs (
                id, user_id, provider, model, task, request_timestamp,
                input_tokens, output_tokens, latency_ms, success, cached,
                fallback_reason, escalation_reason, estimated_cost_usd, error_type, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("usg"),
                user_id,
                provider,
                model,
                task,
                ts,
                int(input_tokens) if input_tokens is not None else None,
                int(output_tokens) if output_tokens is not None else None,
                max(0, int(latency_ms)),
                1 if success else 0,
                1 if cached else 0,
                fallback_reason,
                escalation_reason,
                estimated_cost_usd,
                error_type,
                ts,
            ),
        )
    except Exception as exc:
        logger.debug(f"AI usage tracking write skipped: {exc}")


async def get_usage_summary(limit_recent: int = 25) -> dict[str, Any]:
    """Aggregate usage statistics per provider and per task for monitoring."""
    try:
        by_provider = await db_fetch_all(
            """
            SELECT
                provider,
                COUNT(*) AS total_requests,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) AS successful_requests,
                SUM(CASE WHEN cached = 1 THEN 1 ELSE 0 END) AS cached_hits,
                SUM(CASE WHEN fallback_reason IS NOT NULL THEN 1 ELSE 0 END) AS fallback_requests,
                SUM(input_tokens) AS total_input_tokens,
                SUM(output_tokens) AS total_output_tokens,
                ROUND(AVG(latency_ms), 1) AS avg_latency_ms
            FROM ai_usage_logs
            GROUP BY provider
            ORDER BY total_requests DESC
            """
        )
        by_task = await db_fetch_all(
            """
            SELECT
                task,
                provider,
                model,
                COUNT(*) AS request_count,
                ROUND(AVG(latency_ms), 1) AS avg_latency_ms
            FROM ai_usage_logs
            WHERE success = 1
            GROUP BY task, provider, model
            ORDER BY request_count DESC
            """
        )
        recent = await db_fetch_all(
            """
            SELECT id, provider, model, task, request_timestamp, input_tokens, output_tokens,
                   latency_ms, success, cached, fallback_reason, escalation_reason, error_type
            FROM ai_usage_logs
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (max(1, min(100, int(limit_recent))),),
        )
        return {
            "by_provider": by_provider,
            "by_task": by_task,
            "recent": recent,
        }
    except Exception:
        return {"by_provider": [], "by_task": [], "recent": []}
