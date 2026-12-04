"""Adaptive learning path recommendations router."""

from typing import Optional

from fastapi import APIRouter, Query

from api.models import ProgressRecordRequest
from nova_study.ai.tools import tool_update_learning_progress
from nova_study.database.connection import (
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    now_iso,
)
from nova_study.exceptions import NotFoundError
from nova_study.learning.recommender import generate_learning_recommendations

router = APIRouter(tags=["learning-path"])


@router.get("/learning-path")
async def get_learning_path(
    subject_id: Optional[str] = Query(None),
    refresh: bool = Query(False),
    operation_id: Optional[str] = Query(None),
):
    """Get pending adaptive recommendations, completed activities, and priority concepts."""
    uid = get_active_user_id()
    if refresh:
        await generate_learning_recommendations(
            subject_id=subject_id,
            user_id=uid,
            limit=8,
            persist=True,
            operation_id=operation_id,
        )

    where = "WHERE r.user_id = ?"
    params: list[str] = [uid]
    if subject_id:
        where += " AND r.subject_id = ?"
        params.append(subject_id)

    pending = await db_fetch_all(
        f"""
        SELECT r.*, s.name AS subject_name, c.name AS concept_name,
               COALESCE(sm.mastery_score, 0.0) AS mastery_score,
               COALESCE(sm.mastery_level, 'not_started') AS mastery_level
        FROM learning_recommendations r
        JOIN subjects s ON s.id = r.subject_id
        LEFT JOIN concepts c ON c.id = r.concept_id
        LEFT JOIN student_mastery sm ON sm.concept_id = r.concept_id AND sm.user_id = r.user_id
        {where} AND r.status = 'pending'
        ORDER BY r.priority_score DESC, r.created_at DESC
        """,
        tuple(params),
    )

    if not pending and not refresh:
        await generate_learning_recommendations(
            subject_id=subject_id, user_id=uid, limit=8, persist=True
        )
        pending = await db_fetch_all(
            f"""
            SELECT r.*, s.name AS subject_name, c.name AS concept_name,
                   COALESCE(sm.mastery_score, 0.0) AS mastery_score,
                   COALESCE(sm.mastery_level, 'not_started') AS mastery_level
            FROM learning_recommendations r
            JOIN subjects s ON s.id = r.subject_id
            LEFT JOIN concepts c ON c.id = r.concept_id
            LEFT JOIN student_mastery sm ON sm.concept_id = r.concept_id AND sm.user_id = r.user_id
            {where} AND r.status = 'pending'
            ORDER BY r.priority_score DESC, r.created_at DESC
            """,
            tuple(params),
        )

    completed = await db_fetch_all(
        f"""
        SELECT r.*, s.name AS subject_name, c.name AS concept_name
        FROM learning_recommendations r
        JOIN subjects s ON s.id = r.subject_id
        LEFT JOIN concepts c ON c.id = r.concept_id
        {where} AND r.status = 'completed'
        ORDER BY r.completed_at DESC
        LIMIT 20
        """,
        tuple(params),
    )

    return {
        "recommended": pending,
        "completed": completed,
    }


@router.post("/learning-path/{recommendation_id}/complete")
async def complete_recommendation(recommendation_id: str):
    """Mark a recommended learning activity as completed and update concept study timestamp."""
    uid = get_active_user_id()
    rec = await db_fetch_one(
        "SELECT * FROM learning_recommendations WHERE id = ? AND user_id = ?",
        (recommendation_id, uid),
    )
    if not rec:
        raise NotFoundError(f"Recommendation '{recommendation_id}' not found")

    now = now_iso()
    await db_execute(
        "UPDATE learning_recommendations SET status = 'completed', completed_at = ? WHERE id = ? AND user_id = ?",
        (now, recommendation_id, uid),
    )
    if rec.get("concept_id"):
        await tool_update_learning_progress(
            concept_id=rec["concept_id"],
            activity_type=rec["activity_type"],
            completed_recommendation_id=recommendation_id,
        )
    # Recompute next adaptive recommendations cleanly
    await generate_learning_recommendations(
        subject_id=rec["subject_id"], user_id=uid, limit=8, persist=True
    )
    return {"completed": True, "id": recommendation_id, "completed_at": now}


@router.post("/learning-path/progress")
async def record_progress(payload: ProgressRecordRequest):
    """Record study progress on a concept directly."""
    return await tool_update_learning_progress(
        concept_id=payload.concept_id,
        activity_type=payload.activity_type,
        completed_recommendation_id=payload.completed_recommendation_id,
        practice_correct=payload.practice_correct,
    )
