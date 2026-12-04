"""Unified student learning history router."""

import json
from typing import Optional

from fastapi import APIRouter, Query

from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import db_fetch_all

router = APIRouter(tags=["history"])


@router.get("/history")
async def get_learning_history(subject_id: Optional[str] = Query(None)):
    """Return quiz attempts, tutor study sessions, progress over time, and recurring mistakes."""
    att_where = "WHERE a.user_id = ?"
    att_params: list[str] = [DEFAULT_USER_ID]
    if subject_id:
        att_where += " AND a.subject_id = ?"
        att_params.append(subject_id)

    attempts = await db_fetch_all(
        f"""
        SELECT a.id, a.quiz_id, q.title AS quiz_title, a.subject_id, s.name AS subject_name,
               a.total_questions, a.correct_count, a.score_percent, a.difficulty,
               a.time_taken_seconds, a.completed_at
        FROM assessment_attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN subjects s ON s.id = a.subject_id
        {att_where}
        ORDER BY a.completed_at DESC
        LIMIT 50
        """,
        tuple(att_params),
    )

    ses_where = "WHERE ls.user_id = ?"
    ses_params: list[str] = [DEFAULT_USER_ID]
    if subject_id:
        ses_where += " AND ls.subject_id = ?"
        ses_params.append(subject_id)

    sessions_raw = await db_fetch_all(
        f"""
        SELECT ls.id, ls.subject_id, s.name AS subject_name, ls.title,
               ls.explanation_depth, ls.messages_json, ls.created_at, ls.updated_at
        FROM learning_sessions ls
        LEFT JOIN subjects s ON s.id = ls.subject_id
        {ses_where}
        ORDER BY ls.updated_at DESC
        LIMIT 30
        """,
        tuple(ses_params),
    )
    sessions = []
    for s in sessions_raw:
        try:
            msgs = json.loads(s.get("messages_json") or "[]")
        except Exception:
            msgs = []
        sessions.append(
            {
                "id": s["id"],
                "subject_id": s["subject_id"],
                "subject_name": s["subject_name"],
                "title": s["title"],
                "explanation_depth": s["explanation_depth"],
                "message_count": len(msgs),
                "created_at": s["created_at"],
                "updated_at": s["updated_at"],
            }
        )

    mistake_where = "WHERE m.user_id = ?"
    mistake_params: list[str] = [DEFAULT_USER_ID]
    if subject_id:
        mistake_where += " AND m.subject_id = ?"
        mistake_params.append(subject_id)

    mistakes = await db_fetch_all(
        f"""
        SELECT m.*, c.name AS concept_name, s.name AS subject_name
        FROM mistake_records m
        JOIN concepts c ON c.id = m.concept_id
        JOIN subjects s ON s.id = m.subject_id
        {mistake_where}
        ORDER BY m.occurrence_count DESC, m.last_seen_at DESC
        LIMIT 30
        """,
        tuple(mistake_params),
    )

    progress_timeline = [
        {
            "date": a["completed_at"],
            "score_percent": a["score_percent"],
            "quiz_title": a["quiz_title"],
            "subject_name": a["subject_name"],
        }
        for a in reversed(attempts[:20])
    ]

    return {
        "quiz_history": attempts,
        "study_sessions": sessions,
        "recurring_mistakes": mistakes,
        "progress_timeline": progress_timeline,
    }
