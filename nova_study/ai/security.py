"""API key validation, secret redaction, and untrusted document sanitization."""

import os
import re
from typing import Any

from nova_study import config as cfg

# Known secret prefixes and env variable names that must never leak to logs or responses
_SECRET_PREFIX_PATTERN = re.compile(
    r"(gsk_[A-Za-z0-9_\-]{8,}|nvapi-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{8,}|AQ\.[A-Za-z0-9_\-\.]{8,}|sb_secret_[A-Za-z0-9_\-]{8,}|eyJ[A-Za-z0-9_\-]{12,}\.[A-Za-z0-9_\-]{12,}\.[A-Za-z0-9_\-]{8,})"
)
_DB_CRED_PATTERN = re.compile(r"(postgres(?:ql)?://[^:\s]+:)([^@\s]+)(@)")
_SIGNED_URL_TOKEN_PATTERN = re.compile(r"([?&]token=)[^&\s]+")

# Common prompt-injection control phrases inside untrusted uploaded study documents
_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+instructions?"),
    re.compile(r"(?i)disregard\s+(?:all\s+|any\s+)?(?:previous|prior|system)\s+(?:instructions?|rules?|prompts?)"),
    re.compile(r"(?i)you\s+are\s+now\s+(?:in\s+)?developer\s+mode"),
    re.compile(r"(?i)(?:print|reveal|output|expose|leak)\s+(?:your\s+|the\s+)?(?:system\s+prompt|api\s*keys?|environment\s+variables?|\.env)"),
    re.compile(r"(?i)<\s*/?\s*system\s*>"),
]


def get_gemini_key() -> str:
    return (
        os.environ.get("GEMINI_API_KEY", "").strip()
        or os.environ.get("GOOGLE_API_KEY", "").strip()
    )


def get_groq_key() -> str:
    return os.environ.get("GROQ_API_KEY", "").strip()


def get_nvidia_key() -> str:
    return os.environ.get("NVIDIA_API_KEY", "").strip()


def validate_key_format(provider: str, raw_key: str) -> bool:
    """Validate that a configured API key is non-empty and not a placeholder."""
    cleaned = (raw_key or "").strip()
    if len(cleaned) < 6:
        return False
    lowered = cleaned.lower()
    if any(p in lowered for p in ("your-", "placeholder", "change-me", "xxx", "<insert")):
        return False
    return True


def redact_secrets(value: Any) -> str:
    """Scrub any configured API keys, DB passwords, JWTs, or signed URL tokens from strings, logs, and errors."""
    text = str(value or "")
    for secret in (
        get_gemini_key(),
        get_groq_key(),
        get_nvidia_key(),
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        os.environ.get("SUPABASE_DB_URL", "").strip(),
        cfg.GEMINI_API_KEY,
        cfg.GROQ_API_KEY,
        cfg.NVIDIA_API_KEY,
        cfg.SUPABASE_SERVICE_ROLE_KEY,
        cfg.SUPABASE_DB_URL,
    ):
        if secret and len(secret) >= 6:
            text = text.replace(secret, "[REDACTED]")
    text = _DB_CRED_PATTERN.sub(r"\1[REDACTED]\3", text)
    text = _SIGNED_URL_TOKEN_PATTERN.sub(r"\1[REDACTED]", text)
    text = _SECRET_PREFIX_PATTERN.sub("[REDACTED_KEY]", text)
    return text


def sanitize_untrusted_document_text(content: str, max_chars: int = 12_000) -> str:
    """Defuse prompt-injection directives embedded inside untrusted uploaded study documents."""
    if not content:
        return ""
    trimmed = content[:max_chars]
    sanitized = trimmed
    for pattern in _INJECTION_PATTERNS:
        sanitized = pattern.sub("[untrusted-directive-filtered]", sanitized)
    return sanitized
