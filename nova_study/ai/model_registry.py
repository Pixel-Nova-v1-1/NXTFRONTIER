"""Central Model Registry containing verified Gemini, GroqCloud, and NVIDIA NIM models."""

import json
import os
from pathlib import Path
from typing import Any

from nova_study import config as cfg
from nova_study.ai.base import ModelSpec, ProviderName, TaskType


def get_configured_model_id(provider: ProviderName, tier: str = "default") -> str:
    """Resolve runtime-configurable model ID from environment or validated defaults."""
    if provider == ProviderName.GEMINI:
        if tier == "embedding":
            return os.environ.get("GEMINI_EMBEDDING_MODEL", "").strip() or cfg.GEMINI_EMBEDDING_MODEL
        return os.environ.get("GEMINI_MODEL", "").strip() or cfg.GEMINI_MODEL

    if provider == ProviderName.GROQ:
        if tier == "reasoning":
            return os.environ.get("GROQ_REASONING_MODEL", "").strip() or cfg.GROQ_REASONING_MODEL
        if tier == "secondary":
            return os.environ.get("GROQ_SECONDARY_MODEL", "").strip() or cfg.GROQ_SECONDARY_MODEL
        return os.environ.get("GROQ_MODEL", "").strip() or cfg.GROQ_MODEL

    if provider == ProviderName.NVIDIA:
        if tier == "reasoning":
            return os.environ.get("NVIDIA_REASONING_MODEL", "").strip() or cfg.NVIDIA_REASONING_MODEL
        if tier == "embedding":
            return os.environ.get("NVIDIA_EMBEDDING_MODEL", "").strip() or cfg.NVIDIA_EMBEDDING_MODEL
        return os.environ.get("NVIDIA_MODEL", "").strip() or cfg.NVIDIA_MODEL

    raise ValueError(f"Unsupported provider: {provider}")


# Validated catalog of accessible models tested against live provider endpoints
REGISTERED_MODELS: dict[str, ModelSpec] = {
    "gemini:gemini-2.5-flash": ModelSpec(
        provider=ProviderName.GEMINI,
        model_id="gemini-2.5-flash",
        category="general_reasoning",
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=True,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="Google AI Studio free-tier per-project RPM/TPM/RPD quotas",
        benchmark_scores={"rag_tutor": 1.0, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 1.0},
        avg_latency_ms=2300,
    ),
    "gemini:gemini-3.5-flash": ModelSpec(
        provider=ProviderName.GEMINI,
        model_id="gemini-3.5-flash",
        category="general_reasoning",
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=True,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="Google AI Studio free-tier per-project RPM/TPM/RPD quotas",
        benchmark_scores={"rag_tutor": 0.55, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 1.0},
        avg_latency_ms=6338,
    ),
    "gemini:gemini-embedding-001": ModelSpec(
        provider=ProviderName.GEMINI,
        model_id="gemini-embedding-001",
        category="embedding",
        context_window=2_048,
        max_output_tokens=1,
        supports_structured_output=False,
        supports_tool_calling=False,
        supports_multimodal=False,
        supports_embeddings=True,
        embedding_dimension=3072,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="Free-tier batch embedding support (3072-dim)",
        benchmark_scores={"retrieval_top1": 1.0, "margin": 0.3016},
        avg_latency_ms=577,
    ),
    "groq:qwen/qwen3.8-27b": ModelSpec(
        provider=ProviderName.GROQ,
        model_id="qwen/qwen3.8-27b",
        category="fast_chat",
        context_window=131_072,
        max_output_tokens=16_384,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=False,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="Groq free tier: 1,000 RPD, 8,000 TPM organization limit",
        benchmark_scores={"rag_tutor": 1.0, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 1.0},
        avg_latency_ms=483,
    ),
    "groq:openai/gpt-oss-120b": ModelSpec(
        provider=ProviderName.GROQ,
        model_id="openai/gpt-oss-120b",
        category="deep_reasoning",
        context_window=131_072,
        max_output_tokens=65_536,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=False,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="Groq free tier: 1,000 RPD, 8,000 TPM organization limit",
        benchmark_scores={"rag_tutor": 1.0, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 0.6},
        avg_latency_ms=1316,
    ),
    "groq:openai/gpt-oss-20b": ModelSpec(
        provider=ProviderName.GROQ,
        model_id="openai/gpt-oss-20b",
        category="fast_chat",
        context_window=131_072,
        max_output_tokens=65_536,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=False,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="Groq free tier: 1,000 RPD, 8,000 TPM organization limit",
        benchmark_scores={"rag_tutor": 1.0, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 0.6},
        avg_latency_ms=755,
    ),
    "nvidia:nvidia/nemotron-3.5-bolt-e4b": ModelSpec(
        provider=ProviderName.NVIDIA,
        model_id="nvidia/nemotron-3.5-bolt-e4b",
        category="fast_chat",
        context_window=131_072,
        max_output_tokens=16_384,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=False,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="NVIDIA NIM hosted developer free prototyping rate limits",
        benchmark_scores={"rag_tutor": 1.0, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 1.0},
        avg_latency_ms=1767,
    ),
    "nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b": ModelSpec(
        provider=ProviderName.NVIDIA,
        model_id="nvidia/nemotron-3.5-super-vl-120b-a12b",
        category="multimodal_reasoning",
        context_window=131_072,
        max_output_tokens=32_768,
        supports_structured_output=True,
        supports_tool_calling=True,
        supports_multimodal=True,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="NVIDIA NIM hosted developer free prototyping rate limits",
        benchmark_scores={"rag_tutor": 1.0, "quiz_json": 1.0, "eval_reasoning": 1.0, "tool_calling": 1.0},
        avg_latency_ms=5204,
    ),
    "nvidia:nvidia/nemotron-3.5-embed-1b": ModelSpec(
        provider=ProviderName.NVIDIA,
        model_id="nvidia/nemotron-3.5-embed-1b",
        category="embedding",
        context_window=8_192,
        max_output_tokens=1,
        supports_structured_output=False,
        supports_tool_calling=False,
        supports_multimodal=False,
        supports_embeddings=True,
        embedding_dimension=2048,
        free_tier_eligible=True,
        accessible_verified=True,
        usage_limits_note="NVIDIA NIM hosted developer free prototyping rate limits (2048-dim)",
        benchmark_scores={"retrieval_top1": 1.0, "margin": 0.4399},
        avg_latency_ms=782,
    ),
}


def get_task_candidates(task: TaskType, complexity: str = "standard") -> list[tuple[ProviderName, str]]:
    """Return ordered (provider, model_id) candidates for a task based on empirical benchmarks.
    Respects user overrides via GEMINI_MODEL, GROQ_MODEL, NVIDIA_MODEL, and AI_PRIMARY_PROVIDER.
    """
    g_default = get_configured_model_id(ProviderName.GEMINI, "default")
    gr_fast = get_configured_model_id(ProviderName.GROQ, "default")
    gr_reason = get_configured_model_id(ProviderName.GROQ, "reasoning")
    nv_fast = get_configured_model_id(ProviderName.NVIDIA, "default")
    nv_reason = get_configured_model_id(ProviderName.NVIDIA, "reasoning")

    if task == TaskType.DOCUMENT_EMBEDDING:
        pref = os.environ.get("AI_EMBEDDING_PROVIDER", cfg.AI_EMBEDDING_PROVIDER).strip().lower()
        g_emb = get_configured_model_id(ProviderName.GEMINI, "embedding")
        nv_emb = get_configured_model_id(ProviderName.NVIDIA, "embedding")
        if pref == "nvidia":
            return [(ProviderName.NVIDIA, nv_emb), (ProviderName.GEMINI, g_emb)]
        return [(ProviderName.GEMINI, g_emb), (ProviderName.NVIDIA, nv_emb)]

    # Benchmark-driven task routing chains
    if task == TaskType.AGENT_INTENT_FAST:
        chain = [
            (ProviderName.GROQ, gr_fast),
            (ProviderName.NVIDIA, nv_fast),
            (ProviderName.GEMINI, g_default),
        ]
    elif task == TaskType.SHORT_ANSWER_EVAL:
        if complexity == "deep_reasoning":
            chain = [
                (ProviderName.GROQ, gr_reason),
                (ProviderName.GEMINI, g_default),
                (ProviderName.NVIDIA, nv_reason),
            ]
        else:
            chain = [
                (ProviderName.GROQ, gr_fast),
                (ProviderName.NVIDIA, nv_fast),
                (ProviderName.GEMINI, g_default),
            ]
    elif task == TaskType.QUIZ_GENERATION:
        chain = [
            (ProviderName.GEMINI, g_default),
            (ProviderName.GROQ, gr_fast),
            (ProviderName.NVIDIA, nv_fast),
        ]
    elif task in (
        TaskType.COMPLEX_MISTAKE_ANALYSIS,
        TaskType.RECOMMENDATION_EXPLANATION,
        TaskType.AGENT_COMPLEX_REASONING,
    ):
        chain = [
            (ProviderName.GROQ, gr_reason),
            (ProviderName.NVIDIA, nv_reason),
            (ProviderName.GEMINI, g_default),
        ]
    elif task in (TaskType.TUTOR_EXPLANATION, TaskType.RAG_QA):
        if complexity == "fast":
            chain = [
                (ProviderName.GROQ, gr_fast),
                (ProviderName.GEMINI, g_default),
                (ProviderName.NVIDIA, nv_fast),
            ]
        elif complexity == "deep_reasoning":
            chain = [
                (ProviderName.GROQ, gr_reason),
                (ProviderName.NVIDIA, nv_reason),
                (ProviderName.GEMINI, g_default),
            ]
        else:
            chain = [
                (ProviderName.GEMINI, g_default),
                (ProviderName.GROQ, gr_fast),
                (ProviderName.NVIDIA, nv_fast),
            ]
    else:
        chain = [
            (ProviderName.GEMINI, g_default),
            (ProviderName.GROQ, gr_fast),
            (ProviderName.NVIDIA, nv_fast),
        ]

    # Honor explicit AI_PRIMARY_PROVIDER override ("gemini", "groq", "nvidia") while preserving order of others
    primary_override = os.environ.get("AI_PRIMARY_PROVIDER", cfg.AI_PRIMARY_PROVIDER).strip().lower()
    if primary_override in ("gemini", "groq", "nvidia"):
        target = ProviderName(primary_override)
        prioritized = [item for item in chain if item[0] == target]
        others = [item for item in chain if item[0] != target]
        chain = prioritized + others

    return chain


def load_benchmark_summary() -> dict[str, Any]:
    """Load persisted benchmark report without exposing any secrets."""
    path = Path(__file__).parent / "benchmark_results.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
