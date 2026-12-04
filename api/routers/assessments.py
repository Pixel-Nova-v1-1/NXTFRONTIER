"""Adaptive assessments, quiz generation, scoring, and attempt history router."""

import json
from typing import Optional

from fastapi import APIRouter, Query

from api.models import QuizGenerateRequest, QuizSubmitRequest
from nova_study.database.connection import db_fetch_all, db_fetch_one, get_active_user_id
from nova_study.exceptions import NotFoundError
from nova_study.learning.quiz_engine import generate_adaptive_quiz, submit_quiz_attempt

router = APIRouter(tags=["assessments"])


@router.get("/assessments/quizzes")
async def list_quizzes(subject_id: Optional[str] = Query(None)):
    """List generated quizzes."""
    uid = get_active_user_id()
    where = "WHERE s.user_id = ? AND q.subject_id = ?" if subject_id else "WHERE s.user_id = ?"
    params = (uid, subject_id) if subject_id else (uid,)
    return await db_fetch_all(
        f"""
        SELECT q.*, s.name AS subject_name,
               (SELECT COUNT(*) FROM assessment_attempts a WHERE a.quiz_id = q.id) AS attempt_count,
               (SELECT MAX(a.score_percent) FROM assessment_attempts a WHERE a.quiz_id = q.id) AS best_score
        FROM quizzes q
        JOIN subjects s ON s.id = q.subject_id
        {where}
        ORDER BY q.created_at DESC
        """,
        params,
    )


@router.post("/assessments/generate")
async def generate_quiz(payload: QuizGenerateRequest):
    """Generate an adaptive quiz from the student's study materials."""
    return await generate_adaptive_quiz(
        subject_id=payload.subject_id,
        material_id=payload.material_id,
        concept_id=payload.concept_id,
        topic=payload.topic,
        difficulty=payload.difficulty,
        num_questions=payload.num_questions,
        question_types=list(payload.question_types),
        user_id=get_active_user_id(),
        operation_id=payload.operation_id,
    )


@router.get("/assessments/quizzes/{quiz_id}")
async def get_quiz(quiz_id: str):
    """Get quiz details and questions (without revealing answer keys until submitted)."""
    uid = get_active_user_id()
    quiz = await db_fetch_one(
        "SELECT q.*, s.name AS subject_name FROM quizzes q JOIN subjects s ON s.id = q.subject_id WHERE q.id = ? AND s.user_id = ?",
        (quiz_id, uid),
    )
    if not quiz:
        raise NotFoundError(f"Quiz '{quiz_id}' not found")

    questions = await db_fetch_all(
        "SELECT id, quiz_id, concept_id, question_type, difficulty, prompt, options_json, source_reference FROM questions WHERE quiz_id = ? ORDER BY created_at ASC",
        (quiz_id,),
    )
    formatted = []
    for q in questions:
        try:
            opts = json.loads(q.get("options_json") or "[]")
        except Exception:
            opts = []
        formatted.append(
            {
                "id": q["id"],
                "quiz_id": q["quiz_id"],
                "concept_id": q["concept_id"],
                "question_type": q["question_type"],
                "difficulty": q["difficulty"],
                "prompt": q["prompt"],
                "options": opts,
                "source_reference": q["source_reference"],
            }
        )
    return {
        **quiz,
        "questions": formatted,
    }


@router.post("/assessments/quizzes/{quiz_id}/submit")
async def submit_quiz(quiz_id: str, payload: QuizSubmitRequest):
    """Submit answers for a quiz, score deterministically/selectively, and update mastery."""
    uid = get_active_user_id()
    return await submit_quiz_attempt(
        quiz_id=quiz_id,
        answers=[a.model_dump() for a in payload.answers],
        time_taken_seconds=payload.time_taken_seconds,
        user_id=uid,
        operation_id=payload.operation_id,
    )


@router.get("/assessments/attempts")
async def list_attempts(subject_id: Optional[str] = Query(None)):
    """List past assessment attempts."""
    uid = get_active_user_id()
    where = "WHERE a.user_id = ?"
    params: list[str] = [uid]
    if subject_id:
        where += " AND a.subject_id = ?"
        params.append(subject_id)

    return await db_fetch_all(
        f"""
        SELECT a.*, q.title AS quiz_title, s.name AS subject_name
        FROM assessment_attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN subjects s ON s.id = a.subject_id
        {where}
        ORDER BY a.completed_at DESC
        """,
        tuple(params),
    )


@router.get("/assessments/attempts/{attempt_id}")
async def get_attempt_detail(attempt_id: str):
    """Get question-by-question breakdown for a completed assessment attempt."""
    uid = get_active_user_id()
    attempt = await db_fetch_one(
        """
        SELECT a.*, q.title AS quiz_title, s.name AS subject_name
        FROM assessment_attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN subjects s ON s.id = a.subject_id
        WHERE a.id = ? AND a.user_id = ?
        """,
        (attempt_id, uid),
    )
    if not attempt:
        raise NotFoundError(f"Assessment attempt '{attempt_id}' not found")

    answers = await db_fetch_all(
        """
        SELECT sa.*, q.prompt, q.question_type, q.correct_answer, q.explanation, q.source_reference
        FROM student_answers sa
        JOIN questions q ON q.id = sa.question_id
        WHERE sa.attempt_id = ?
        ORDER BY sa.created_at ASC
        """,
        (attempt_id,),
    )
    return {
        **attempt,
        "answers": answers,
    }
