"""Classify Gemini and external AI exceptions into Nova Study domain errors."""

from loguru import logger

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


def classify_error(exception: BaseException) -> tuple[type[NovaStudyError], str]:
    """Map raw SDK/network exceptions into user-friendly domain exceptions."""
    if isinstance(exception, NovaStudyError):
        return type(exception), str(exception)

    raw = str(exception)
    lowered = f"{type(exception).__name__.lower()}: {raw.lower()}"

    if any(k in lowered for k in ("api_key_invalid", "invalid api key", "unauthorized", "401", "permission_denied", "403")):
        return (
            AuthenticationError,
            "Gemini API authentication failed. Verify GEMINI_API_KEY on the backend.",
        )

    if any(k in lowered for k in ("resource_exhausted", "quota", "daily limit", "insufficient_quota")):
        return (
            QuotaExhaustedError,
            "Gemini free-tier quota is currently exhausted. Your study materials and progress are safely saved — please retry once quota resets.",
        )

    if any(k in lowered for k in ("429", "rate limit", "too many requests")):
        return (
            RateLimitError,
            "Gemini API rate limit reached. Please wait a few seconds and try again.",
        )

    if any(k in lowered for k in ("model not found", "404", "not found for api version")):
        return (
            ConfigurationError,
            "Configured Gemini model was not found. Check GEMINI_MODEL in your backend environment.",
        )

    if any(k in lowered for k in ("timeout", "timed out")):
        return (
            NetworkError,
            "The AI request timed out. Please try again with a shorter question or smaller selection.",
        )

    if any(k in lowered for k in ("connect", "dns", "network")):
        return (
            NetworkError,
            "Could not reach Gemini API. Check your internet connection and try again.",
        )

    if any(k in lowered for k in ("context length", "token limit", "maximum context", "too large")):
        return (
            ContextLengthExceededError,
            "The study context exceeded the model's input limit. Try scoping to a specific material.",
        )

    if any(k in lowered for k in ("500", "502", "503", "unavailable", "overloaded")):
        return (
            ExternalServiceError,
            "Gemini service is temporarily busy. Please try again shortly.",
        )

    logger.warning(f"Unclassified Gemini/external error ({type(exception).__name__}): {raw}")
    truncated = raw if len(raw) <= 180 else raw[:180] + "..."
    return ExternalServiceError, f"AI service error: {truncated}"
