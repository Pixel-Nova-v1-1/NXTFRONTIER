"""Pydantic request and response schemas for Nova Study API."""

from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class SubjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    color_token: str = Field(default="fern", max_length=32)
    exam_date: Optional[str] = None


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=1000)
    color_token: Optional[str] = Field(None, max_length=32)
    exam_date: Optional[str] = None


class ConceptCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    source_material_id: Optional[str] = None


class PrerequisiteCreate(BaseModel):
    concept_id: str
    prerequisite_concept_id: str
    strength: Literal["required", "recommended"] = "required"


class TutorMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    subject_id: Optional[str] = None
    material_id: Optional[str] = None
    session_id: Optional[str] = None
    explanation_depth: Literal["simple", "standard", "detailed"] = "standard"
    operation_id: Optional[str] = Field(default=None, max_length=80)


class QuizGenerateRequest(BaseModel):
    subject_id: str
    material_id: Optional[str] = None
    concept_id: Optional[str] = None
    topic: Optional[str] = None
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    num_questions: int = Field(default=5, ge=1, le=10)
    question_types: List[Literal["mcq", "true_false", "short_answer"]] = Field(
        default=["mcq", "true_false"]
    )
    operation_id: Optional[str] = Field(default=None, max_length=80)


class AnswerSubmissionItem(BaseModel):
    question_id: str
    student_answer: str = ""


class QuizSubmitRequest(BaseModel):
    answers: List[AnswerSubmissionItem]
    time_taken_seconds: int = Field(default=0, ge=0)
    operation_id: Optional[str] = Field(default=None, max_length=80)


class SettingsUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    email: Optional[str] = Field(None, max_length=200)
    study_goal: Optional[str] = Field(None, max_length=500)
    preferred_difficulty: Optional[Literal["easy", "medium", "hard"]] = None
    daily_target_minutes: Optional[int] = Field(None, ge=5, le=600)


class ProgressRecordRequest(BaseModel):
    concept_id: str
    activity_type: str = "study"
    completed_recommendation_id: Optional[str] = None
    practice_correct: Optional[bool] = None


class MindMapGenerateRequest(BaseModel):
    subject_id: str
    material_id: Optional[str] = None
    focus_topic: Optional[str] = Field(default=None, max_length=200)
    operation_id: Optional[str] = Field(default=None, max_length=80)


class MindMapExpandNodeRequest(BaseModel):
    node_id: str = Field(..., min_length=1, max_length=80)
    operation_id: Optional[str] = Field(default=None, max_length=80)
