"""Gemini AI client and single central orchestrator for Nova Study."""

from .gemini_client import (
    GeminiClient,
    gemini_client,
    get_gemini_api_key,
    get_gemini_embedding_model,
    get_gemini_model,
    is_gemini_configured,
)

__all__ = [
    "GeminiClient",
    "gemini_client",
    "get_gemini_api_key",
    "get_gemini_embedding_model",
    "get_gemini_model",
    "is_gemini_configured",
]
