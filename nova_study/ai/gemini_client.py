"""Free-tier optimized Gemini API client for Nova Study."""

import asyncio
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.database.connection import db_execute, db_fetch_one
from nova_study.exceptions import (
    ConfigurationError,
    IncompleteGenerationError,
    NovaStudyError,
    QuotaExhaustedError,
    RateLimitError,
)
from nova_study.utils.error_classifier import classify_error
from nova_study.utils.text_utils import clean_thinking_content


def get_gemini_api_key() -> str:
    """Resolve Gemini API key from environment without caching stale blanks."""
    return (
        os.environ.get("GEMINI_API_KEY", "").strip()
        or os.environ.get("GOOGLE_API_KEY", "").strip()
        or cfg.GEMINI_API_KEY
    )


def get_gemini_model() -> str:
    """Resolve configurable Gemini chat/generation model name."""
    return os.environ.get("GEMINI_MODEL", "").strip() or cfg.GEMINI_MODEL


def get_gemini_embedding_model() -> str:
    """Resolve configurable Gemini embedding model name."""
    return os.environ.get("GEMINI_EMBEDDING_MODEL", "").strip() or cfg.GEMINI_EMBEDDING_MODEL


def is_gemini_configured() -> bool:
    """Return True if a non-empty Gemini API key is configured."""
    return bool(get_gemini_api_key())


def _cache_key(kind: str, model: str, payload: str) -> str:
    digest = hashlib.sha256(f"{kind}:{model}:{payload}".encode("utf-8")).hexdigest()
    return f"{kind}:{digest}"


async def _get_cached_response(cache_key: str) -> Optional[Any]:
    row = await db_fetch_one(
        "SELECT payload_json, expires_at FROM ai_response_cache WHERE cache_key = ?",
        (cache_key,),
    )
    if not row:
        return None
    try:
        expires = datetime.fromisoformat(row["expires_at"])
        if expires < datetime.now(timezone.utc):
            return None
        return json.loads(row["payload_json"])
    except Exception:
        return None


async def _set_cached_response(
    cache_key: str, kind: str, payload: Any, ttl_hours: int = 24
) -> None:
    now = datetime.now(timezone.utc)
    expires = (now + timedelta(hours=ttl_hours)).isoformat()
    await db_execute(
        """
        INSERT OR REPLACE INTO ai_response_cache (cache_key, kind, payload_json, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (cache_key, kind, json.dumps(payload), expires, now.isoformat()),
    )


def _strip_json_fences(raw: str) -> str:
    cleaned = clean_thinking_content(raw).strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


class GeminiClient:
    """Resilient, free-tier optimized wrapper around Google GenAI SDK."""

    def _build_sdk_client(self) -> Any:
        api_key = get_gemini_api_key()
        if not api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured on the backend. Add it to your .env file to enable AI Tutor explanations, quiz generation, and semantic evaluation."
            )
        from google import genai

        return genai.Client(api_key=api_key)

    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        temperature: float = 0.3,
        max_output_tokens: Optional[int] = None,
        cache_kind: Optional[str] = None,
        cache_ttl_hours: int = 24,
    ) -> str:
        """Generate text with timeout, exponential backoff, quota handling, and optional caching."""
        model = get_gemini_model()
        max_tokens = max_output_tokens or cfg.GEMINI_MAX_OUTPUT_TOKENS
        prompt_trimmed = prompt[:32_000]

        ckey: Optional[str] = None
        if cache_kind:
            ckey = _cache_key(cache_kind, model, f"{system_instruction or ''}\n{prompt_trimmed}")
            cached = await _get_cached_response(ckey)
            if isinstance(cached, str) and cached.strip():
                logger.info(f"Gemini cache hit: kind={cache_kind} model={model}")
                return cached

        client = self._build_sdk_client()
        from google.genai import types

        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_tokens,
        )

        last_exc: Optional[BaseException] = None
        for attempt in range(1, cfg.GEMINI_MAX_RETRIES + 1):
            started = time.perf_counter()
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        client.models.generate_content,
                        model=model,
                        contents=prompt_trimmed,
                        config=gen_config,
                    ),
                    timeout=cfg.GEMINI_TIMEOUT_SECONDS,
                )
                text = clean_thinking_content(getattr(response, "text", "") or "").strip()
                if not text:
                    raise IncompleteGenerationError(
                        "Gemini returned an empty response. Please try rephrasing your question."
                    )
                latency_ms = int((time.perf_counter() - started) * 1000)
                logger.info(
                    f"Gemini generate_text ok model={model} latency_ms={latency_ms} chars={len(text)}"
                )
                if ckey:
                    await _set_cached_response(ckey, cache_kind or "text", text, ttl_hours=cache_ttl_hours)
                return text
            except NovaStudyError as exc:
                last_exc = exc
                if isinstance(exc, QuotaExhaustedError) or isinstance(exc, IncompleteGenerationError):
                    raise
                if attempt >= cfg.GEMINI_MAX_RETRIES:
                    raise
            except Exception as exc:
                exc_cls, msg = classify_error(exc)
                last_exc = exc_cls(msg)
                latency_ms = int((time.perf_counter() - started) * 1000)
                logger.warning(
                    f"Gemini attempt {attempt}/{cfg.GEMINI_MAX_RETRIES} failed ({exc_cls.__name__}, {latency_ms}ms): {msg}"
                )
                if exc_cls is QuotaExhaustedError:
                    raise last_exc from exc
                if exc_cls not in (RateLimitError,) and "503" not in str(exc) and "unavailable" not in str(exc).lower():
                    if not isinstance(last_exc, RateLimitError) and attempt >= cfg.GEMINI_MAX_RETRIES:
                        raise last_exc from exc
                    if exc_cls.__name__ in ("AuthenticationError", "ConfigurationError", "ContextLengthExceededError"):
                        raise last_exc from exc
                if attempt >= cfg.GEMINI_MAX_RETRIES:
                    raise last_exc from exc

            backoff = min(8.0, 1.5 * (2 ** (attempt - 1)))
            await asyncio.sleep(backoff)

        assert last_exc is not None
        raise last_exc

    async def generate_json(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_output_tokens: Optional[int] = None,
        cache_kind: Optional[str] = None,
        cache_ttl_hours: int = 24,
    ) -> Any:
        """Generate structured JSON from Gemini and parse it safely."""
        model = get_gemini_model()
        max_tokens = max_output_tokens or cfg.GEMINI_MAX_OUTPUT_TOKENS
        prompt_trimmed = prompt[:32_000]

        ckey: Optional[str] = None
        if cache_kind:
            ckey = _cache_key(cache_kind, model, f"{system_instruction or ''}\n{prompt_trimmed}")
            cached = await _get_cached_response(ckey)
            if cached is not None:
                logger.info(f"Gemini JSON cache hit: kind={cache_kind} model={model}")
                return cached

        client = self._build_sdk_client()
        from google.genai import types

        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        )

        last_exc: Optional[BaseException] = None
        for attempt in range(1, cfg.GEMINI_MAX_RETRIES + 1):
            started = time.perf_counter()
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        client.models.generate_content,
                        model=model,
                        contents=prompt_trimmed,
                        config=gen_config,
                    ),
                    timeout=cfg.GEMINI_TIMEOUT_SECONDS,
                )
                raw = getattr(response, "text", "") or ""
                cleaned = _strip_json_fences(raw)
                parsed = json.loads(cleaned)
                latency_ms = int((time.perf_counter() - started) * 1000)
                logger.info(
                    f"Gemini generate_json ok model={model} latency_ms={latency_ms}"
                )
                if ckey:
                    await _set_cached_response(ckey, cache_kind or "json", parsed, ttl_hours=cache_ttl_hours)
                return parsed
            except json.JSONDecodeError as exc:
                last_exc = IncompleteGenerationError(
                    "Gemini returned malformed structured output. Please try again."
                )
                logger.warning(f"Gemini JSON decode error attempt {attempt}: {exc}")
                if attempt >= cfg.GEMINI_MAX_RETRIES:
                    raise last_exc from exc
            except Exception as exc:
                exc_cls, msg = classify_error(exc)
                last_exc = exc_cls(msg)
                if exc_cls in (QuotaExhaustedError,):
                    raise last_exc from exc
                if exc_cls.__name__ in ("AuthenticationError", "ConfigurationError", "ContextLengthExceededError"):
                    raise last_exc from exc
                if attempt >= cfg.GEMINI_MAX_RETRIES:
                    raise last_exc from exc

            await asyncio.sleep(min(8.0, 1.5 * (2 ** (attempt - 1))))

        assert last_exc is not None
        raise last_exc

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized embedding vectors in batches using Gemini."""
        if not texts:
            return []
        client = self._build_sdk_client()
        model = get_gemini_embedding_model()
        batch_size = 20
        vectors: list[list[float]] = []

        for i in range(0, len(texts), batch_size):
            batch = [t[:4000] for t in texts[i : i + batch_size]]
            started = time.perf_counter()
            try:
                resp = await asyncio.wait_for(
                    asyncio.to_thread(
                        client.models.embed_content,
                        model=model,
                        contents=batch,
                    ),
                    timeout=cfg.GEMINI_TIMEOUT_SECONDS,
                )
                embeddings = getattr(resp, "embeddings", None) or []
                for emb in embeddings:
                    vals = list(getattr(emb, "values", []) or [])
                    vectors.append(vals)
                latency_ms = int((time.perf_counter() - started) * 1000)
                logger.info(
                    f"Gemini embed_texts ok model={model} count={len(batch)} latency_ms={latency_ms}"
                )
            except Exception as exc:
                exc_cls, msg = classify_error(exc)
                raise exc_cls(msg) from exc

        return vectors


gemini_client = GeminiClient()
