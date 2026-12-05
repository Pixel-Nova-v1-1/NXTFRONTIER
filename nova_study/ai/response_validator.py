"""Response cleaning, private CoT stripping, and Pydantic schema validation."""

import json
import re
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError

from nova_study.exceptions import IncompleteGenerationError, InvalidInputError
from nova_study.utils.text_utils import clean_thinking_content


class TutorSynthesisSchema(BaseModel):
    answer: str = Field(..., min_length=1)
    suggested_followups: list[str] = Field(default_factory=list)


class GeneratedQuestionSchema(BaseModel):
    question_type: str = "mcq"
    concept_name: str = "General Concept"
    difficulty: str = "medium"
    prompt: str = Field(..., min_length=3)
    options: list[str] = Field(default_factory=list)
    correct_answer: str = Field(..., min_length=1)
    explanation: str = "Review the cited study material section."
    source_reference: str = ""


class QuizPayloadSchema(BaseModel):
    title: str = "Study Quiz"
    questions: list[GeneratedQuestionSchema] = Field(..., min_length=1)


class ShortAnswerEvalSchema(BaseModel):
    score: float = Field(..., ge=0.0, le=1.0)
    is_correct: Optional[bool] = None
    feedback: str = "Evaluated against reference answer."
    mistake_category: str = "none"


class ToolArgsRetrieveSchema(BaseModel):
    query: str = Field(..., min_length=1, max_length=600)
    subject_id: Optional[str] = None
    material_id: Optional[str] = None
    limit: int = Field(default=5, ge=1, le=8)


class ToolArgsSubjectScopeSchema(BaseModel):
    subject_id: Optional[str] = None
    concept_id: Optional[str] = None
    limit: int = Field(default=5, ge=1, le=10)
    use_semantic: bool = False


def strip_reasoning_and_fences(raw: str) -> str:
    """Remove private <think> blocks and markdown code fences without exposing CoT."""
    cleaned = clean_thinking_content(raw or "").strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


def parse_json_strict(raw: str) -> Any:
    """Extract and parse valid JSON from a model completion or raise IncompleteGenerationError."""
    cleaned = strip_reasoning_and_fences(raw)
    if not cleaned:
        raise IncompleteGenerationError("Model returned an empty structured output.")

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Attempt safe extraction of outer JSON object if model wrapped JSON in brief prose
        obj_start = cleaned.find("{")
        obj_end = cleaned.rfind("}")
        if 0 <= obj_start < obj_end:
            candidate = cleaned[obj_start : obj_end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError as exc:
                raise IncompleteGenerationError("Model returned malformed JSON output.") from exc
        raise IncompleteGenerationError("Model returned non-JSON output when structured JSON was required.")


_FENCE_OR_MATH_RE = re.compile(r"(```[\s\S]*?```|\$\$[\s\S]*?\$\$|\$[^\n$]+\$)")
_ESCAPED_NEWLINE_RE = re.compile(
    r"\\r\\n|(?<![:\\])\\n(?!(?:eq|e|ot|abla|u|i|ewline|atural|less|gtr|sim|leq|geq|mid|subset|supset|in|parallel|vdash|vDash|exists|forall)\b)"
)


def normalize_ai_markdown(text: str) -> str:
    """Unescape literal \\n sequences emitted by LLMs while preserving code and LaTeX math."""
    if not text or ("\\n" not in text and "\\r" not in text):
        return (text or "").strip()

    parts = _FENCE_OR_MATH_RE.split(text)
    for idx in range(0, len(parts), 2):
        segment = parts[idx]
        # Iteratively unescape pairs like \n\n -> \n + \n cleanly
        segment = _ESCAPED_NEWLINE_RE.sub("\n", segment)
        segment = _ESCAPED_NEWLINE_RE.sub("\n", segment)
        parts[idx] = segment

    normalized = "".join(parts)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def validate_tutor_payload(data: Any) -> TutorSynthesisSchema:
    try:
        validated = TutorSynthesisSchema.model_validate(data)
        validated.answer = normalize_ai_markdown(validated.answer)
        validated.suggested_followups = [normalize_ai_markdown(f) for f in validated.suggested_followups]
        return validated
    except ValidationError as exc:
        raise IncompleteGenerationError(f"Invalid tutor response schema: {exc.errors()[0]['msg']}") from exc


def validate_quiz_payload(data: Any) -> QuizPayloadSchema:
    try:
        payload = {"questions": data} if isinstance(data, list) else data
        validated = QuizPayloadSchema.model_validate(payload)
        validated.title = normalize_ai_markdown(validated.title)
        for q in validated.questions:
            q.prompt = normalize_ai_markdown(q.prompt)
            q.explanation = normalize_ai_markdown(q.explanation)
        return validated
    except ValidationError as exc:
        raise IncompleteGenerationError(f"Invalid quiz schema: {exc.errors()[0]['msg']}") from exc


def validate_short_answer_eval(data: Any) -> ShortAnswerEvalSchema:
    try:
        parsed = ShortAnswerEvalSchema.model_validate(data)
        parsed.feedback = normalize_ai_markdown(parsed.feedback)
        if parsed.is_correct is None:
            parsed.is_correct = parsed.score >= 0.65
        return parsed
    except ValidationError as exc:
        raise IncompleteGenerationError(f"Invalid evaluation schema: {exc.errors()[0]['msg']}") from exc


def validate_tool_arguments(tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Validate orchestrator tool arguments via Pydantic to prevent unvalidated argument injection."""
    if not isinstance(raw_args, dict):
        raise InvalidInputError(f"Arguments for tool '{tool_name}' must be an object")

    if tool_name == "retrieve_study_material":
        validated = ToolArgsRetrieveSchema.model_validate(raw_args)
        return validated.model_dump()

    if tool_name in ("identify_knowledge_gaps", "get_student_mastery", "get_prerequisites", "recommend_learning_activity", "analyse_mistakes"):
        validated_scope = ToolArgsSubjectScopeSchema.model_validate(raw_args)
        dumped = validated_scope.model_dump()
        if tool_name == "identify_knowledge_gaps":
            return {"subject_id": dumped["subject_id"]}
        if tool_name == "recommend_learning_activity":
            return {"subject_id": dumped["subject_id"], "limit": dumped["limit"]}
        if tool_name == "analyse_mistakes":
            if not dumped["subject_id"]:
                raise InvalidInputError("subject_id is required for analyse_mistakes")
            return {
                "subject_id": dumped["subject_id"],
                "concept_id": dumped["concept_id"],
                "use_semantic": dumped["use_semantic"],
            }
        return {"subject_id": dumped["subject_id"], "concept_id": dumped["concept_id"]}

    # Allow remaining predefined internal tools with shallow scalar sanitization
    return {k: v for k, v in raw_args.items() if isinstance(k, str) and len(k) <= 64}
