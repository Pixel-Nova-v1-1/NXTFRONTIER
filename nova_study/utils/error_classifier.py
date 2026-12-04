"""Provider-agnostic exception classifier with strict secret redaction."""

from loguru import logger

from nova_study.ai.security import redact_secrets
from nova_study.exceptions import (
    AuthenticationError,
    ConfigurationError,
    ContextLengthExceededError,
    ExternalServiceError,
    NetworkError,
    NovaStudyError,
    QuotaExhaustedError,
    RateLimitError,
)


def classify_error(
    exception: BaseException,
    provider: str = "AI provider",
) -> tuple[type[NovaStudyError], str]:
    """Map raw SDK/HTTP exceptions into redacted, user-friendly Nova Study domain exceptions."""
    label = {
        "gemini": "Google Gemini",
        "groq": "GroqCloud",
        "nvidia": "NVIDIA NIM",
    }.get(provider.lower(), provider)

    if isinstance(exception, NovaStudyError):
        return type(exception), redact_secrets(str(exception))

    safe_raw = redact_secrets(str(exception))
    lowered = f"{type(exception).__name__.lower()}: {safe_raw.lower()}"

    if any(
        k in lowered
        for k in (
            "api_key_invalid",
            "invalid api key",
            "invalid_api_key",
            "unauthorized",
            "http 401",
            "status 401",
            " 401 ",
            "permission_denied",
            "http 403",
            "status 403",
        )
    ):
        return (
            AuthenticationError,
            f"{label} authentication failed. Verify the corresponding API key in your backend .env file.",
        )

    if any(
        k in lowered
        for k in (
            "resource_exhausted",
            "quota",
            "daily limit",
            "insufficient_quota",
            "tokens per day",
            "requests per day",
        )
    ):
        return (
            QuotaExhaustedError,
            f"{label} free-tier quota is currently exhausted. Your study materials and progress are safely saved.",
        )

    if any(k in lowered for k in ("429", "rate limit", "rate_limit", "too many requests")):
        return (
            RateLimitError,
            f"{label} rate limit reached. Retrying or switching provider automatically.",
        )

    if any(
        k in lowered
        for k in (
            "model not found",
            "model_not_found",
            "http 404",
            "status 404",
            "not found for api version",
            "no longer available",
            "http 410",
            "end of life",
        )
    ):
        return (
            ConfigurationError,
            f"Configured {label} model is unavailable on this account. Check model settings in backend .env.",
        )

    if any(k in lowered for k in ("timeout", "timed out", "deadline_exceeded", "deadline expired")):
        return (
            NetworkError,
            f"{label} request timed out before completion.",
        )

    if any(k in lowered for k in ("connect", "dns", "network", "connection error")):
        return (
            NetworkError,
            f"Could not reach {label}. Check network connectivity.",
        )

    if any(
        k in lowered
        for k in ("context length", "context_length", "token limit", "maximum context", "too large", "413")
    ):
        return (
            ContextLengthExceededError,
            f"Input exceeded {label}'s context window. Try scoping to a specific study material.",
        )

    if any(k in lowered for k in ("500", "502", "503", "504", "unavailable", "overloaded", "bad gateway")):
        return (
            ExternalServiceError,
            f"{label} service is temporarily unavailable.",
        )

    logger.warning(f"Unclassified {label} error ({type(exception).__name__}): {safe_raw[:200]}")
    truncated = safe_raw if len(safe_raw) <= 180 else safe_raw[:180] + "..."
    return ExternalServiceError, f"{label} error: {truncated}"
