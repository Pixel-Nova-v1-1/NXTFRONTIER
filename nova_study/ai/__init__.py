"""Provider-independent AI package for Nova Study."""

from typing import Any

from nova_study.ai.base import (
    AIRequest,
    AIResponse,
    ComplexityTier,
    EmbeddingResponse,
    ProviderName,
    TaskType,
)

__all__ = [
    "AIRequest",
    "AIResponse",
    "ComplexityTier",
    "EmbeddingResponse",
    "GeminiClient",
    "ModelRouter",
    "ProviderName",
    "TaskType",
    "gemini_client",
    "is_gemini_configured",
    "model_router",
]


def __getattr__(name: str) -> Any:
    if name in ("GeminiClient", "gemini_client", "is_gemini_configured"):
        from nova_study.ai import gemini_client as _gc

        return getattr(_gc, name)
    if name in ("ModelRouter", "model_router"):
        from nova_study.ai import model_router as _mr

        return getattr(_mr, name)
    raise AttributeError(f"module 'nova_study.ai' has no attribute {name!r}")
