"""Task Classifier determining task type, complexity tier, and deterministic tool plans."""

from dataclasses import dataclass
from typing import Any, Optional

from nova_study.ai.base import ComplexityTier, TaskType


@dataclass(frozen=True)
class ClassifiedTurn:
    """Classification output for an incoming student or orchestrator request."""

    intent: str
    task_type: TaskType
    complexity: ComplexityTier
    planned_tools: list[dict[str, Any]]
    requires_llm_planning: bool = False
    escalation_reason: Optional[str] = None


_COMPLEX_REASONING_CUES = (
    "compare",
    "contrast",
    "derive",
    "proof",
    "prove",
    "step by step",
    "step-by-step",
    "why does",
    "in depth",
    "deeply",
    "misconception",
    "pattern",
    "root cause",
    "relationship between",
)


def classify_tutor_complexity(message: str, explanation_depth: str = "standard") -> tuple[ComplexityTier, Optional[str]]:
    """Determine whether a Tutor / RAG turn is fast, standard, or requires deep reasoning."""
    lower = (message or "").lower().strip()
    if explanation_depth == "detailed":
        return ComplexityTier.DEEP_REASONING, "student_requested_detailed_depth"
    if any(cue in lower for cue in _COMPLEX_REASONING_CUES) or len(lower) > 260:
        return ComplexityTier.DEEP_REASONING, "multi_concept_or_analytical_query"
    if explanation_depth == "simple" and len(lower) < 140:
        return ComplexityTier.FAST, None
    return ComplexityTier.STANDARD, None


def classify_short_answer_complexity(
    question_prompt: str, reference_answer: str, student_answer: str
) -> tuple[ComplexityTier, Optional[str]]:
    """Escalate ambiguous or lengthy descriptive answers to a deep-reasoning model."""
    s_clean = student_answer.strip()
    if len(s_clean) > 220 or len(reference_answer.strip()) > 260:
        return ComplexityTier.DEEP_REASONING, "long_descriptive_response"
    # Partial keyword overlap (0.20..0.55) indicates nuanced/ambiguous wording needing stronger reasoning
    ref_words = {w for w in reference_answer.lower().split() if len(w) > 3}
    stu_words = {w for w in s_clean.lower().split() if len(w) > 3}
    if ref_words and len(stu_words) >= 6:
        overlap = len(ref_words & stu_words) / len(ref_words)
        if 0.15 <= overlap <= 0.55:
            return ComplexityTier.DEEP_REASONING, "ambiguous_partial_concept_overlap"
    return ComplexityTier.FAST, None


def classify_orchestrator_turn(
    message: str,
    subject_id: Optional[str],
    material_id: Optional[str],
    explanation_depth: str = "standard",
) -> ClassifiedTurn:
    """Deterministically classify common student intents; flag compound turns for optional fast LLM tool selection."""
    lower = (message or "").lower().strip()
    complexity, esc_reason = classify_tutor_complexity(message, explanation_depth)
    calls: list[dict[str, Any]] = []

    asks_gaps = any(k in lower for k in ("weak", "gap", "struggling", "mistake", "misconception"))
    asks_recs = any(k in lower for k in ("recommend", "next", "what should i study", "learning path", "study plan"))
    asks_mastery = any(k in lower for k in ("mastery", "progress", "how am i doing", "accuracy"))
    asks_prereq = any(k in lower for k in ("prerequisite", "before learning", "depend on"))
    asks_quiz = any(k in lower for k in ("quiz me", "generate a quiz", "make a quiz", "test me on"))

    # Compound analytical request (e.g., gaps + recommendations + notes)
    matched_intents = sum([asks_gaps, asks_recs, asks_mastery, asks_prereq])
    if matched_intents >= 2:
        if asks_gaps:
            calls.append({"tool": "identify_knowledge_gaps", "args": {"subject_id": subject_id}})
            if subject_id:
                calls.append({"tool": "analyse_mistakes", "args": {"subject_id": subject_id, "use_semantic": True}})
        if asks_prereq:
            calls.append({"tool": "get_prerequisites", "args": {"subject_id": subject_id}})
        if asks_mastery:
            calls.append({"tool": "get_student_mastery", "args": {"subject_id": subject_id}})
        if asks_recs:
            calls.append({"tool": "recommend_learning_activity", "args": {"subject_id": subject_id, "limit": 5}})
        return ClassifiedTurn(
            intent="multi_step_diagnostic",
            task_type=TaskType.AGENT_COMPLEX_REASONING,
            complexity=ComplexityTier.DEEP_REASONING,
            planned_tools=calls,
            requires_llm_planning=False,
            escalation_reason="compound_multi_tool_diagnostic",
        )

    if asks_gaps:
        calls.append({"tool": "identify_knowledge_gaps", "args": {"subject_id": subject_id}})
        if subject_id:
            calls.append({"tool": "analyse_mistakes", "args": {"subject_id": subject_id, "use_semantic": False}})
        return ClassifiedTurn(
            intent="gap_analysis",
            task_type=TaskType.COMPLEX_MISTAKE_ANALYSIS,
            complexity=ComplexityTier.DEEP_REASONING,
            planned_tools=calls,
            escalation_reason="knowledge_gap_and_mistake_analysis",
        )

    if asks_recs:
        calls.append({"tool": "recommend_learning_activity", "args": {"subject_id": subject_id, "limit": 5}})
        return ClassifiedTurn(
            intent="learning_recommendation",
            task_type=TaskType.RECOMMENDATION_EXPLANATION,
            complexity=ComplexityTier.STANDARD,
            planned_tools=calls,
        )

    if asks_mastery:
        calls.append({"tool": "get_student_mastery", "args": {"subject_id": subject_id}})
        return ClassifiedTurn(
            intent="mastery_status",
            task_type=TaskType.TUTOR_EXPLANATION,
            complexity=ComplexityTier.FAST,
            planned_tools=calls,
        )

    if asks_prereq:
        calls.append({"tool": "get_prerequisites", "args": {"subject_id": subject_id}})
        return ClassifiedTurn(
            intent="prerequisite_check",
            task_type=TaskType.TUTOR_EXPLANATION,
            complexity=ComplexityTier.STANDARD,
            planned_tools=calls,
        )

    if asks_quiz and subject_id:
        calls.append(
            {
                "tool": "generate_quiz",
                "args": {
                    "subject_id": subject_id,
                    "material_id": material_id,
                    "topic": message[:100],
                    "num_questions": 5,
                },
            }
        )
        return ClassifiedTurn(
            intent="quiz_generation",
            task_type=TaskType.QUIZ_GENERATION,
            complexity=ComplexityTier.STANDARD,
            planned_tools=calls,
        )

    # Default grounded RAG Tutor flow
    calls.append(
        {
            "tool": "retrieve_study_material",
            "args": {
                "query": message,
                "subject_id": subject_id,
                "material_id": material_id,
                "limit": 5,
            },
        }
    )
    if subject_id:
        calls.append({"tool": "get_student_mastery", "args": {"subject_id": subject_id}})

    return ClassifiedTurn(
        intent="tutor_rag_qa",
        task_type=TaskType.RAG_QA,
        complexity=complexity,
        planned_tools=calls,
        escalation_reason=esc_reason,
    )
