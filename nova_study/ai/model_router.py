"""Central Multi-Provider AI Model Router with intelligent fallback, caching, and circuit breakers."""

import asyncio
import hashlib
import os
import random
from typing import Any, Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.ai.base import (
    AIRequest,
    AIResponse,
    EmbeddingResponse,
    ProviderAdapter,
    ProviderName,
    TaskType,
)
from nova_study.ai.model_registry import (
    REGISTERED_MODELS,
    get_configured_model_id,
    get_task_candidates,
)
from nova_study.ai.providers import gemini_provider, groq_provider, nvidia_provider
from nova_study.ai.security import redact_secrets
from nova_study.ai.usage_tracker import (
    build_cache_key,
    circuit_breaker,
    deduplicated_call,
    get_cached_payload,
    rate_limiter,
    record_usage,
    set_cached_payload,
)
from nova_study.exceptions import (
    AuthenticationError,
    ConfigurationError,
    ContextLengthExceededError,
    ExternalServiceError,
    NovaStudyError,
    QuotaExhaustedError,
)


def _get_max_retries() -> int:
    raw = os.environ.get("AI_MAX_RETRIES", "").strip()
    return max(0, min(4, int(raw))) if raw else cfg.AI_MAX_RETRIES


def _get_request_timeout() -> float:
    raw = os.environ.get("AI_REQUEST_TIMEOUT", "").strip()
    return max(5.0, float(raw)) if raw else float(cfg.AI_REQUEST_TIMEOUT)


def _is_fallback_enabled() -> bool:
    raw = os.environ.get("AI_FALLBACK_ENABLED", "").strip()
    if raw:
        return raw.lower() not in ("0", "false", "no")
    return cfg.AI_FALLBACK_ENABLED


def _get_user_rpm_limit() -> int:
    raw = os.environ.get("AI_USER_RATE_LIMIT_RPM", "").strip()
    return int(raw) if raw else cfg.AI_USER_RATE_LIMIT_RPM


# Conservative per-provider RPM guards respecting free-tier ceilings before hitting upstream 429s
_PROVIDER_RPM_LIMITS: dict[ProviderName, int] = {
    ProviderName.GEMINI: 25,
    ProviderName.GROQ: 28,
    ProviderName.NVIDIA: 25,
}


class ModelRouter:
    """Routes Nova Study AI tasks across Gemini, GroqCloud, and NVIDIA NIM with resilience."""

    def __init__(self) -> None:
        self.adapters: dict[ProviderName, ProviderAdapter] = {
            ProviderName.GEMINI: gemini_provider,
            ProviderName.GROQ: groq_provider,
            ProviderName.NVIDIA: nvidia_provider,
        }

    def configured_providers(self) -> list[str]:
        return [p.value for p, adapter in self.adapters.items() if adapter.is_configured()]

    def is_any_provider_configured(self) -> bool:
        return len(self.configured_providers()) > 0

    def get_routing_status(self) -> dict[str, Any]:
        """Return safe, key-free status of providers, active models, task routing, and circuit breakers."""
        breakers = circuit_breaker.snapshot()
        providers_info = {}
        for pname, adapter in self.adapters.items():
            configured = adapter.is_configured()
            b_info = breakers.get(pname.value, {"open": False, "consecutive_failures": 0, "cooldown_remaining_seconds": 0})
            providers_info[pname.value] = {
                "configured": configured,
                "available": configured and not b_info["open"],
                "default_model": get_configured_model_id(pname, "default"),
                "reasoning_model": get_configured_model_id(pname, "reasoning") if pname != ProviderName.GEMINI else get_configured_model_id(pname, "default"),
                "circuit_breaker": b_info,
            }

        task_routes = {}
        for task in TaskType:
            cands = get_task_candidates(task, "standard")
            active_cands = [
                f"{p.value}:{m}"
                for p, m in cands
                if self.adapters[p].is_configured()
            ]
            task_routes[task.value] = {
                "preferred_chain": [f"{p.value}:{m}" for p, m in cands],
                "active_chain": active_cands,
                "selected_primary": active_cands[0] if active_cands else None,
            }

        return {
            "routing_mode": os.environ.get("AI_ROUTING_MODE", cfg.AI_ROUTING_MODE),
            "primary_provider_preference": os.environ.get("AI_PRIMARY_PROVIDER", cfg.AI_PRIMARY_PROVIDER),
            "fallback_enabled": _is_fallback_enabled(),
            "configured_providers": self.configured_providers(),
            "providers": providers_info,
            "task_routing": task_routes,
            "registered_models": [
                {
                    "provider": spec.provider.value,
                    "model_id": spec.model_id,
                    "category": spec.category,
                    "context_window": spec.context_window,
                    "supports_structured_output": spec.supports_structured_output,
                    "supports_tool_calling": spec.supports_tool_calling,
                    "supports_multimodal": spec.supports_multimodal,
                    "supports_embeddings": spec.supports_embeddings,
                    "embedding_dimension": spec.embedding_dimension,
                    "free_tier_eligible": spec.free_tier_eligible,
                    "usage_limits_note": spec.usage_limits_note,
                    "benchmark_scores": spec.benchmark_scores,
                    "avg_latency_ms": spec.avg_latency_ms,
                }
                for spec in REGISTERED_MODELS.values()
            ],
        }

    async def discover_live_models(self) -> dict[str, Any]:
        """Query live authenticated model catalogs for each configured provider."""
        results: dict[str, Any] = {}
        for pname, adapter in self.adapters.items():
            if not adapter.is_configured():
                results[pname.value] = {"configured": False, "accessible": False, "models": []}
                continue
            try:
                models = await adapter.discover_models(timeout_seconds=12.0)
                results[pname.value] = {
                    "configured": True,
                    "accessible": True,
                    "count": len(models),
                    "models": models,
                }
            except Exception as exc:
                results[pname.value] = {
                    "configured": True,
                    "accessible": False,
                    "models": [],
                    "error": redact_secrets(exc),
                }
        return results

    async def route_request(self, request: AIRequest) -> AIResponse:
        """Select optimal accessible model, execute with retries & schema validation, and fall back safely."""
        if not self.is_any_provider_configured():
            raise ConfigurationError(
                "No AI provider API keys are configured on the backend. Configure GEMINI_API_KEY, GROQ_API_KEY, or NVIDIA_API_KEY in .env."
            )

        # Enforce per-user rate limit
        rate_limiter.check_and_record(f"user:{request.user_id}", _get_user_rpm_limit())

        # Check persistent SQLite response cache when applicable
        ckey: Optional[str] = None
        if request.cache_kind:
            ckey = build_cache_key(
                request.cache_kind,
                request.task.value,
                f"{request.expect_json}:{request.system_instruction or ''}\n{request.prompt[:24_000]}",
            )
            cached = await get_cached_payload(ckey)
            if isinstance(cached, dict) and ("text" in cached or "parsed_json" in cached):
                resp = AIResponse(
                    provider=str(cached.get("provider", "cache")),
                    model=str(cached.get("model", "cached")),
                    task=request.task.value,
                    text=str(cached.get("text", "")),
                    parsed_json=cached.get("parsed_json"),
                    cached=True,
                )
                await record_usage(
                    provider=resp.provider,
                    model=resp.model,
                    task=request.task.value,
                    latency_ms=0,
                    success=True,
                    cached=True,
                    user_id=request.user_id,
                )
                return resp

        dedupe_hash = hashlib.sha256(
            f"{request.task.value}:{request.expect_json}:{request.system_instruction or ''}:{request.prompt[:16_000]}".encode("utf-8")
        ).hexdigest()

        async def _execute_routed() -> AIResponse:
            candidates = get_task_candidates(request.task, request.complexity.value)
            configured_cands = [
                (prov, mid) for prov, mid in candidates if self.adapters[prov].is_configured()
            ]
            if not configured_cands:
                raise ConfigurationError("No compatible AI provider is configured for this task.")

            if not _is_fallback_enabled():
                configured_cands = configured_cands[:1]

            max_retries = _get_max_retries()
            timeout = _get_request_timeout()
            prior_failures: list[str] = []
            last_error: Optional[NovaStudyError] = None

            for idx, (prov, model_id) in enumerate(configured_cands):
                is_open, cb_reason = circuit_breaker.is_open(prov.value)
                if is_open:
                    prior_failures.append(f"{prov.value}:circuit_open({cb_reason or 'degraded'})")
                    continue

                adapter = self.adapters[prov]
                fallback_reason = "; ".join(prior_failures) if idx > 0 and prior_failures else None

                for attempt in range(1, max_retries + 2):
                    try:
                        rate_limiter.check_and_record(f"prov:{prov.value}", _PROVIDER_RPM_LIMITS[prov])
                        resp = await adapter.generate(request, model_id=model_id, timeout_seconds=timeout)
                        resp.fallback_used = bool(fallback_reason)
                        resp.fallback_reason = fallback_reason
                        resp.escalation_reason = request.escalation_reason

                        circuit_breaker.record_success(prov.value)
                        await record_usage(
                            provider=prov.value,
                            model=model_id,
                            task=request.task.value,
                            latency_ms=resp.latency_ms,
                            success=True,
                            input_tokens=resp.input_tokens,
                            output_tokens=resp.output_tokens,
                            cached=False,
                            fallback_reason=fallback_reason,
                            escalation_reason=request.escalation_reason,
                            estimated_cost_usd=0.0,
                            user_id=request.user_id,
                        )
                        if fallback_reason:
                            logger.info(
                                f"AI fallback succeeded: task={request.task.value} -> {prov.value}:{model_id} (reason={fallback_reason})"
                            )
                        if ckey and not request.tools:
                            await set_cached_payload(
                                ckey,
                                request.cache_kind or request.task.value,
                                {
                                    "provider": resp.provider,
                                    "model": resp.model,
                                    "text": resp.text,
                                    "parsed_json": resp.parsed_json,
                                },
                                ttl_hours=request.cache_ttl_hours,
                            )
                        return resp
                    except NovaStudyError as exc:
                        last_error = exc
                        err_name = type(exc).__name__
                        await record_usage(
                            provider=prov.value,
                            model=model_id,
                            task=request.task.value,
                            latency_ms=0,
                            success=False,
                            fallback_reason=fallback_reason,
                            escalation_reason=request.escalation_reason,
                            error_type=err_name,
                            user_id=request.user_id,
                        )
                        # Never retry quota exhaustion, auth failures, missing models, or context-window overflow on the same provider
                        non_retryable = isinstance(
                            exc,
                            (AuthenticationError, QuotaExhaustedError, ConfigurationError, ContextLengthExceededError),
                        )
                        if non_retryable or attempt > max_retries:
                            circuit_breaker.record_failure(prov.value, exc, err_name)
                            prior_failures.append(f"{prov.value}:{err_name}")
                            logger.warning(
                                f"Provider {prov.value}:{model_id} failed for task={request.task.value} ({err_name}); trying next fallback if available"
                            )
                            break

                        backoff = min(3.5, (0.5 * (2 ** (attempt - 1))) + random.uniform(0.05, 0.25))
                        await asyncio.sleep(backoff)

            if last_error is not None:
                raise last_error
            raise ExternalServiceError(
                "All configured AI providers are temporarily unavailable or cooling down. Your study progress is safely saved — please retry shortly."
            )

        return await deduplicated_call(dedupe_hash, _execute_routed)

    async def route_embeddings(
        self,
        texts: list[str],
        *,
        input_type: str = "passage",
        preferred_dimension: Optional[int] = None,
        user_id: str = cfg.DEFAULT_USER_ID,
    ) -> EmbeddingResponse:
        """Route document/query embeddings while respecting vector dimensional compatibility."""
        if not texts:
            return EmbeddingResponse(provider="none", model="none", vectors=[], dimension=0)

        candidates = get_task_candidates(TaskType.DOCUMENT_EMBEDDING)
        # Filter by preferred_dimension when querying already-indexed chunks so 3072-dim and 2048-dim never mismatch
        if preferred_dimension is not None:
            matching: list[tuple[ProviderName, str]] = []
            for prov, mid in candidates:
                spec = REGISTERED_MODELS.get(f"{prov.value}:{mid}")
                if spec is None or spec.embedding_dimension in (None, preferred_dimension):
                    matching.append((prov, mid))
            candidates = matching

        configured = [(p, m) for p, m in candidates if self.adapters[p].is_configured()]
        if not configured:
            raise ConfigurationError("No embedding-capable AI provider (Gemini or NVIDIA NIM) is configured.")

        if not _is_fallback_enabled():
            configured = configured[:1]

        timeout = _get_request_timeout()
        prior_failures: list[str] = []
        last_exc: Optional[NovaStudyError] = None

        for idx, (prov, model_id) in enumerate(configured):
            cb_key = f"embed:{prov.value}"
            is_open, cb_reason = circuit_breaker.is_open(cb_key)
            if is_open:
                prior_failures.append(f"{prov.value}:circuit_open({cb_reason or 'degraded'})")
                continue

            fallback_reason = "; ".join(prior_failures) if idx > 0 and prior_failures else None
            try:
                emb_resp = await self.adapters[prov].embed(
                    texts, model_id=model_id, timeout_seconds=timeout, input_type=input_type
                )
                emb_resp.fallback_reason = fallback_reason
                circuit_breaker.record_success(cb_key)
                await record_usage(
                    provider=prov.value,
                    model=model_id,
                    task=TaskType.DOCUMENT_EMBEDDING.value,
                    latency_ms=emb_resp.latency_ms,
                    success=True,
                    input_tokens=emb_resp.input_tokens,
                    fallback_reason=fallback_reason,
                    estimated_cost_usd=0.0,
                    user_id=user_id,
                )
                return emb_resp
            except NovaStudyError as exc:
                last_exc = exc
                err_name = type(exc).__name__
                circuit_breaker.record_failure(cb_key, exc, err_name)
                prior_failures.append(f"{prov.value}:{err_name}")
                await record_usage(
                    provider=prov.value,
                    model=model_id,
                    task=TaskType.DOCUMENT_EMBEDDING.value,
                    latency_ms=0,
                    success=False,
                    fallback_reason=fallback_reason,
                    error_type=err_name,
                    user_id=user_id,
                )

        if last_exc is not None:
            raise last_exc
        raise ExternalServiceError("Embedding providers are temporarily unavailable.")


model_router = ModelRouter()
