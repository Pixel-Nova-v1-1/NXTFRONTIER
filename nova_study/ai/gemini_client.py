"""Low-level Google Gemini SDK wrapper (used by GeminiProvider; never exposes keys)."""

import asyncio
import os
import time
from typing import Any, Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.ai.response_validator import parse_json_strict, strip_reasoning_and_fences
from nova_study.ai.security import get_gemini_key, validate_key_format
from nova_study.exceptions import ConfigurationError, IncompleteGenerationError
from nova_study.utils.error_classifier import classify_error


def get_gemini_api_key() -> str:
    """Resolve Gemini API key from backend environment."""
    return get_gemini_key()


def get_gemini_model() -> str:
    """Resolve configurable Gemini generation model ID."""
    return os.environ.get("GEMINI_MODEL", "").strip() or cfg.GEMINI_MODEL


def get_gemini_embedding_model() -> str:
    """Resolve configurable Gemini embedding model ID."""
    return os.environ.get("GEMINI_EMBEDDING_MODEL", "").strip() or cfg.GEMINI_EMBEDDING_MODEL


def is_gemini_configured() -> bool:
    """Return True if a valid-format Gemini API key is configured on the backend."""
    return validate_key_format("gemini", get_gemini_api_key())


class GeminiClient:
    """Low-level Google GenAI SDK driver with strict HTTP timeouts and token telemetry."""

    def __init__(self) -> None:
        self._last_usage: tuple[Optional[int], Optional[int]] = (None, None)

    def pop_last_usage(self) -> tuple[Optional[int], Optional[int]]:
        usage = self._last_usage
        self._last_usage = (None, None)
        return usage

    def _build_sdk_client(self, timeout_seconds: float = 30.0) -> Any:
        api_key = get_gemini_api_key()
        if not validate_key_format("gemini", api_key):
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured on the backend. Add it to your backend .env file."
            )
        from google import genai
        from google.genai import types

        timeout_ms = max(3000, int(timeout_seconds * 1000))
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    async def generate_text(
        self,
        prompt: str,
        *,
        model: Optional[str] = None,
        system_instruction: Optional[str] = None,
        temperature: float = 0.25,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        **_: Any,
    ) -> str:
        """Execute a single bounded text generation request on Gemini."""
        target_model = model or get_gemini_model()
        max_tokens = max_output_tokens or cfg.AI_MAX_OUTPUT_TOKENS
        timeout = timeout_seconds or float(cfg.AI_REQUEST_TIMEOUT)
        prompt_trimmed = prompt[:32_000]
        self._last_usage = (None, None)

        client = self._build_sdk_client(timeout_seconds=timeout)
        from google.genai import types

        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_tokens,
        )
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=target_model,
                    contents=prompt_trimmed,
                    config=gen_config,
                ),
                timeout=timeout,
            )
            usage = getattr(response, "usage_metadata", None)
            in_tok = getattr(usage, "prompt_token_count", None) if usage else None
            out_tok = getattr(usage, "candidates_token_count", None) if usage else None
            self._last_usage = (in_tok, out_tok)

            text = strip_reasoning_and_fences(getattr(response, "text", "") or "")
            if not text:
                raise IncompleteGenerationError("Google Gemini returned an empty response.")
            return text
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="gemini")
            raise exc_cls(msg) from exc

    async def generate_json(
        self,
        prompt: str,
        *,
        model: Optional[str] = None,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        **_: Any,
    ) -> Any:
        """Execute a single bounded structured-JSON generation request on Gemini."""
        target_model = model or get_gemini_model()
        max_tokens = max_output_tokens or cfg.AI_MAX_OUTPUT_TOKENS
        timeout = timeout_seconds or float(cfg.AI_REQUEST_TIMEOUT)
        prompt_trimmed = prompt[:32_000]
        self._last_usage = (None, None)

        client = self._build_sdk_client(timeout_seconds=timeout)
        from google.genai import types

        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        )
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=target_model,
                    contents=prompt_trimmed,
                    config=gen_config,
                ),
                timeout=timeout,
            )
            usage = getattr(response, "usage_metadata", None)
            in_tok = getattr(usage, "prompt_token_count", None) if usage else None
            out_tok = getattr(usage, "candidates_token_count", None) if usage else None
            self._last_usage = (in_tok, out_tok)

            raw = getattr(response, "text", "") or ""
            return parse_json_strict(raw)
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="gemini")
            raise exc_cls(msg) from exc

    async def generate_with_tools(
        self,
        prompt: str,
        tools: list[dict[str, Any]],
        *,
        model: Optional[str] = None,
        system_instruction: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Execute native function calling on Gemini."""
        target_model = model or get_gemini_model()
        timeout = timeout_seconds or float(cfg.AI_REQUEST_TIMEOUT)
        self._last_usage = (None, None)

        client = self._build_sdk_client(timeout_seconds=timeout)
        from google.genai import types

        decls = []
        for t in tools:
            fn = t.get("function", t)
            decls.append(
                types.FunctionDeclaration(
                    name=str(fn["name"]),
                    description=str(fn.get("description", "")),
                    parameters_json_schema=fn.get("parameters", {"type": "object", "properties": {}}),
                )
            )
        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.0,
            tools=[types.Tool(function_declarations=decls)],
        )
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=target_model,
                    contents=prompt[:16_000],
                    config=gen_config,
                ),
                timeout=timeout,
            )
            usage = getattr(response, "usage_metadata", None)
            self._last_usage = (
                getattr(usage, "prompt_token_count", None) if usage else None,
                getattr(usage, "candidates_token_count", None) if usage else None,
            )
            calls: list[dict[str, Any]] = []
            for fc in getattr(response, "function_calls", None) or []:
                calls.append(
                    {
                        "name": str(getattr(fc, "name", "")),
                        "arguments": dict(getattr(fc, "args", None) or {}),
                    }
                )
            text = strip_reasoning_and_fences(getattr(response, "text", "") or "") if not calls else ""
            return text, calls
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="gemini")
            raise exc_cls(msg) from exc

    async def embed_texts(
        self,
        texts: list[str],
        *,
        model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> list[list[float]]:
        """Generate dense embedding vectors in batches using Gemini."""
        if not texts:
            return []
        timeout = timeout_seconds or float(cfg.GEMINI_TIMEOUT_SECONDS)
        client = self._build_sdk_client(timeout_seconds=timeout)
        target_model = model or get_gemini_embedding_model()
        batch_size = 20
        vectors: list[list[float]] = []

        for i in range(0, len(texts), batch_size):
            batch = [t[:4000] for t in texts[i : i + batch_size]]
            started = time.perf_counter()
            try:
                resp = await asyncio.wait_for(
                    asyncio.to_thread(
                        client.models.embed_content,
                        model=target_model,
                        contents=batch,
                    ),
                    timeout=timeout,
                )
                embeddings = getattr(resp, "embeddings", None) or []
                for emb in embeddings:
                    vals = list(getattr(emb, "values", []) or [])
                    if vals:
                        vectors.append(vals)
                latency_ms = int((time.perf_counter() - started) * 1000)
                logger.debug(
                    f"Gemini embed_texts ok model={target_model} count={len(batch)} latency_ms={latency_ms}"
                )
            except Exception as exc:
                exc_cls, msg = classify_error(exc, provider="gemini")
                raise exc_cls(msg) from exc

        return vectors

    async def list_models(self, timeout_seconds: float = 15.0) -> list[str]:
        """Discover accessible Gemini models via authenticated API."""
        client = self._build_sdk_client(timeout_seconds=timeout_seconds)
        try:
            items = await asyncio.wait_for(
                asyncio.to_thread(lambda: list(client.models.list())),
                timeout=timeout_seconds,
            )
            out = []
            for m in items:
                raw_name = str(getattr(m, "name", "") or "")
                out.append(raw_name.removeprefix("models/"))
            return [x for x in out if x]
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="gemini")
            raise exc_cls(msg) from exc


gemini_client = GeminiClient()
