"""Provider-independent AI types and adapter contract for Nova Study."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class ProviderName(str, Enum):
    GEMINI = "gemini"
    GROQ = "groq"
    NVIDIA = "nvidia"


class TaskType(str, Enum):
    TUTOR_EXPLANATION = "tutor_explanation"
    RAG_QA = "rag_qa"
    QUIZ_GENERATION = "quiz_generation"
    SHORT_ANSWER_EVAL = "short_answer_evaluation"
    COMPLEX_MISTAKE_ANALYSIS = "complex_mistake_analysis"
    RECOMMENDATION_EXPLANATION = "recommendation_explanation"
    AGENT_INTENT_FAST = "agent_intent_fast"
    AGENT_COMPLEX_REASONING = "agent_complex_reasoning"
    DOCUMENT_EMBEDDING = "document_embedding"


class ComplexityTier(str, Enum):
    FAST = "fast"
    STANDARD = "standard"
    DEEP_REASONING = "deep_reasoning"


@dataclass(frozen=True)
class ModelSpec:
    """Metadata and benchmarked capability profile for a registered model."""

    provider: ProviderName
    model_id: str
    category: str  # "fast_chat", "general_reasoning", "deep_reasoning", "multimodal_reasoning", "embedding"
    context_window: int
    max_output_tokens: int
    supports_structured_output: bool
    supports_tool_calling: bool
    supports_multimodal: bool
    supports_embeddings: bool = False
    embedding_dimension: Optional[int] = None
    free_tier_eligible: bool = True
    accessible_verified: bool = True
    usage_limits_note: str = ""
    benchmark_scores: dict[str, float] = field(default_factory=dict)
    avg_latency_ms: Optional[int] = None


@dataclass
class ToolCallSpec:
    """Normalized tool call returned by a provider adapter."""

    name: str
    arguments: dict[str, Any]


@dataclass
class AIRequest:
    """Provider-independent AI generation request."""

    task: TaskType
    prompt: str
    system_instruction: Optional[str] = None
    temperature: float = 0.2
    max_output_tokens: int = 1600
    expect_json: bool = False
    tools: Optional[list[dict[str, Any]]] = None
    complexity: ComplexityTier = ComplexityTier.STANDARD
    cache_kind: Optional[str] = None
    cache_ttl_hours: int = 12
    user_id: str = "student_default"
    escalation_reason: Optional[str] = None


@dataclass
class AIResponse:
    """Normalized AI response returned by provider adapters and router."""

    provider: str
    model: str
    task: str
    text: str = ""
    parsed_json: Any = None
    tool_calls: list[ToolCallSpec] = field(default_factory=list)
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    latency_ms: int = 0
    cached: bool = False
    fallback_used: bool = False
    fallback_reason: Optional[str] = None
    escalation_reason: Optional[str] = None
    rate_limit_info: dict[str, str] = field(default_factory=dict)


@dataclass
class EmbeddingResponse:
    """Normalized embedding response with dimensional metadata."""

    provider: str
    model: str
    vectors: list[list[float]]
    dimension: int
    latency_ms: int = 0
    input_tokens: Optional[int] = None
    fallback_reason: Optional[str] = None


class ProviderAdapter(ABC):
    """Uniform application-level contract implemented by Gemini, Groq, and NVIDIA NIM."""

    provider_name: ProviderName

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if a valid-format API key is present without exposing its value."""

    @abstractmethod
    async def discover_models(self, timeout_seconds: float = 15.0) -> list[str]:
        """Query the provider's live model listing endpoint."""

    @abstractmethod
    async def generate(
        self,
        request: AIRequest,
        model_id: str,
        timeout_seconds: float,
    ) -> AIResponse:
        """Execute a text, structured-JSON, or tool-calling completion."""

    async def embed(
        self,
        texts: list[str],
        model_id: str,
        timeout_seconds: float,
        *,
        input_type: str = "passage",
    ) -> EmbeddingResponse:
        """Generate dense vector embeddings if supported by this provider."""
        raise NotImplementedError(f"{self.provider_name.value} adapter does not support embeddings")
