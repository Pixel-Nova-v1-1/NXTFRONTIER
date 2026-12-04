"""Aggregated student dashboard metrics router."""

from fastapi import APIRouter

from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import db_fetch_all, db_fetch_one
from nova_study.learning.gap_detector import detect_knowledge_gaps
from nova_study.learning.recommender import generate_learning_recommendations

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
async def get_dashboard():
    """Return real aggregated student learning progress, subjects, weak concepts, and recommendations."""
    user = await db_fetch_one("SELECT * FROM users WHERE id = ?", (DEFAULT_USER_ID,))
    subjects = await db_fetch_all(
        """
        SELECT
            s.*,
            (SELECT COUNT(*) FROM study_materials m WHERE m.subject_id = s.id) AS material_count,
            (SELECT COUNT(*) FROM concepts c WHERE c.subject_id = s.id) AS concept_count,
            COALESCE(
                (SELECT ROUND(AVG(sm.mastery_score) * 100, 1) FROM student_mastery sm WHERE sm.subject_id = s.id AND sm.user_id = ?),
                0.0
            ) AS mastery_percent
        FROM subjects s
        WHERE s.user_id = ?
        ORDER BY s.updated_at DESC
        """,
        (DEFAULT_USER_ID, DEFAULT_USER_ID),
    )

    mastery_stats = await db_fetch_one(
        """
        SELECT
            COUNT(*) AS tracked_concepts,
            SUM(CASE WHEN mastery_level = 'mastered' THEN 1 ELSE 0 END) AS mastered_count,
            SUM(CASE WHEN mastery_level = 'developing' THEN 1 ELSE 0 END) AS developing_count,
            SUM(CASE WHEN mastery_level = 'weak' THEN 1 ELSE 0 END) AS weak_count,
            COALESCE(ROUND(AVG(mastery_score) * 100, 1), 0.0) AS average_mastery_percent
        FROM student_mastery
        WHERE user_id = ?
        """,
        (DEFAULT_USER_ID,),
    )

    attempt_stats = await db_fetch_one(
        """
        SELECT
            COUNT(*) AS total_attempts,
            COALESCE(ROUND(AVG(score_percent), 1), 0.0) AS average_score_percent
        FROM assessment_attempts
        WHERE user_id = ?
        """,
        (DEFAULT_USER_ID,),
    )

    recent_attempts = await db_fetch_all(
        """
        SELECT a.id, a.quiz_id, q.title AS quiz_title, s.name AS subject_name,
               a.score_percent, a.correct_count, a.total_questions, a.difficulty, a.completed_at
        FROM assessment_attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN subjects s ON s.id = a.subject_id
        WHERE a.user_id = ?
        ORDER BY a.completed_at DESC
        LIMIT 6
        """,
        (DEFAULT_USER_ID,),
    )

    recent_sessions = await db_fetch_all(
        """
        SELECT ls.id, ls.title, ls.session_type, ls.subject_id, s.name AS subject_name, ls.updated_at
        FROM learning_sessions ls
        LEFT JOIN subjects s ON s.id = ls.subject_id
        WHERE ls.user_id = ?
        ORDER BY ls.updated_at DESC
        LIMIT 5
        """,
        (DEFAULT_USER_ID,),
    )

    gaps = await detect_knowledge_gaps(user_id=DEFAULT_USER_ID)
    weak_concepts = [g for g in gaps if g["mastery_level"] in ("weak", "not_started")][:5]

    recs = await db_fetch_all(
        """
        SELECT r.*, s.name AS subject_name, c.name AS concept_name
        FROM learning_recommendations r
        JOIN subjects s ON s.id = r.subject_id
        LEFT JOIN concepts c ON c.id = r.concept_id
        WHERE r.user_id = ? AND r.status = 'pending'
        ORDER BY r.priority_score DESC, r.created_at DESC
        LIMIT 5
        """,
        (DEFAULT_USER_ID,),
    )
    if not recs and subjects:
        recs = await generate_learning_recommendations(user_id=DEFAULT_USER_ID, limit=5, persist=True)

    return {
        "student": {
            "name": user["name"] if user else "Student",
            "study_goal": user["study_goal"] if user else "",
        },
        "overview": {
            "subject_count": len(subjects),
            "tracked_concepts": int((mastery_stats or {}).get("tracked_concepts") or 0),
            "mastered_count": int((mastery_stats or {}).get("mastered_count") or 0),
            "developing_count": int((mastery_stats or {}).get("developing_count") or 0),
            "weak_count": int((mastery_stats or {}).get("weak_count") or 0),
            "average_mastery_percent": float((mastery_stats or {}).get("average_mastery_percent") or 0.0),
            "total_assessments": int((attempt_stats or {}).get("total_attempts") or 0),
            "average_assessment_score": float((attempt_stats or {}).get("average_score_percent") or 0.0),
        },
        "subjects": subjects,
        "weak_concepts": weak_concepts,
        "recommended_activities": recs,
        "recent_assessments": recent_attempts,
        "recent_sessions": recent_sessions,
    }
