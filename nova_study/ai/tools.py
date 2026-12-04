"""Controlled tool registry for the Central Nova Study AI Agent Orchestrator."""

from typing import Any, Awaitable, Callable, Dict, Optional

from nova_study.ai.base import AIRequest, ComplexityTier, TaskType
from nova_study.ai.model_router import model_router
from nova_study.ai.prompt_registry import TUTOR_SYSTEM_PROMPT, build_concept_explanation_prompt
from nova_study.ai.tutor_context import fetch_recent_tutor_context
from nova_study.database.connection import (
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import InvalidInputError, NotFoundError
from nova_study.ingestion.retriever import retrieve_relevant_chunks
from nova_study.learning.gap_detector import analyze_mistakes_with_gemini, detect_knowledge_gaps
from nova_study.learning.mastery import record_concept_attempt
from nova_study.learning.quiz_engine import generate_adaptive_quiz, submit_quiz_attempt
from nova_study.learning.recommender import generate_learning_recommendations


async def tool_retrieve_study_material(
    *,
    query: str,
    subject_id: Optional[str] = None,
    material_id: Optional[str] = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Retrieve grounded chunks with page/slide citations from uploaded materials."""
    chunks = await retrieve_relevant_chunks(
        query,
        subject_id=subject_id,
        material_id=material_id,
        limit=min(5, max(1, int(limit))),
    )
    return {
        "count": len(chunks),
        "chunks": [
            {
                "chunk_id": c.chunk_id,
                "material_id": c.material_id,
                "material_title": c.material_title,
                "page_number": c.page_number,
                "slide_number": c.slide_number,
                "section_title": c.section_title,
                "citation": c.citation_label,
                "score": c.score,
                "content": c.content[:1200],
            }
            for c in chunks
        ],
    }


async def tool_explain_concept(
    *,
    concept_name: str,
    subject_id: Optional[str] = None,
    material_id: Optional[str] = None,
    depth: str = "standard",
    context_text: Optional[str] = None,
) -> dict[str, Any]:
    """Explain a concept grounded in retrieved material using simple/standard/detailed depth."""
    depth = depth if depth in ("simple", "standard", "detailed") else "standard"
    chunks = await retrieve_relevant_chunks(
        concept_name, subject_id=subject_id, material_id=material_id, limit=4
    )
    citations = [
        {
            "material_id": c.material_id,
            "material_title": c.material_title,
            "page_number": c.page_number,
            "slide_number": c.slide_number,
            "citation": c.citation_label,
            "excerpt": c.content[:260],
        }
        for c in chunks
    ]
    ctx = context_text or "\n\n".join(
        f"[{c.citation_label}]\n{c.content[:1000]}" for c in chunks
    )
    if not ctx.strip():
        return {
            "concept_name": concept_name,
            "depth": depth,
            "grounded": False,
            "explanation": (
                f"I could not find uploaded study material covering '{concept_name}'. "
                "Upload relevant notes or slides for this subject so I can give you a grounded explanation with citations."
            ),
            "citations": [],
        }

    prompt = build_concept_explanation_prompt(
        concept_name=concept_name,
        depth=depth,
        context_text=ctx,
    )
    complexity = (
        ComplexityTier.DEEP_REASONING
        if depth == "detailed"
        else (ComplexityTier.FAST if depth == "simple" else ComplexityTier.STANDARD)
    )
    ai_resp = await model_router.route_request(
        AIRequest(
            task=TaskType.TUTOR_EXPLANATION,
            prompt=prompt,
            system_instruction=TUTOR_SYSTEM_PROMPT,
            temperature=0.25,
            max_output_tokens=1400,
            expect_json=False,
            complexity=complexity,
            cache_kind=f"explain_{depth}",
            cache_ttl_hours=12,
        )
    )
    return {
        "concept_name": concept_name,
        "depth": depth,
        "grounded": True,
        "explanation": ai_resp.text,
        "provider": ai_resp.provider,
        "model": ai_resp.model,
        "citations": citations,
    }


async def tool_generate_quiz(
    *,
    subject_id: str,
    material_id: Optional[str] = None,
    concept_id: Optional[str] = None,
    topic: Optional[str] = None,
    difficulty: str = "medium",
    num_questions: int = 5,
    question_types: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Generate a material- or topic-based quiz."""
    if not subject_id:
        raise InvalidInputError("subject_id is required to generate a quiz")
    return await generate_adaptive_quiz(
        subject_id=subject_id,
        material_id=material_id,
        concept_id=concept_id,
        topic=topic,
        difficulty=difficulty,
        num_questions=num_questions,
        question_types=question_types,
        user_id=get_active_user_id(),
    )


async def tool_evaluate_answer(
    *,
    quiz_id: str,
    answers: list[dict[str, str]],
    time_taken_seconds: int = 0,
) -> dict[str, Any]:
    """Evaluate a submitted quiz attempt and update mastery."""
    return await submit_quiz_attempt(
        quiz_id=quiz_id,
        answers=answers,
        time_taken_seconds=time_taken_seconds,
    )


async def tool_analyse_mistakes(
    *,
    subject_id: str,
    concept_id: Optional[str] = None,
    use_semantic: bool = False,
) -> dict[str, Any]:
    """Analyze recorded mistakes for a subject or concept."""
    uid = get_active_user_id()
    if use_semantic:
        return await analyze_mistakes_with_gemini(subject_id=subject_id, concept_id=concept_id, user_id=uid)
    rows = await db_fetch_all(
        """
        SELECT m.concept_id, c.name AS concept_name, m.mistake_category,
               m.misconception_summary, m.occurrence_count, m.last_seen_at
        FROM mistake_records m
        JOIN concepts c ON c.id = m.concept_id
        WHERE m.user_id = ? AND m.subject_id = ? AND m.resolved = 0
        ORDER BY m.occurrence_count DESC, m.last_seen_at DESC
        LIMIT 10
        """,
        (uid, subject_id),
    )
    if concept_id:
        rows = [r for r in rows if r["concept_id"] == concept_id]
    return {
        "total_records": len(rows),
        "patterns": rows,
    }


async def tool_get_student_mastery(
    *,
    subject_id: Optional[str] = None,
    concept_id: Optional[str] = None,
) -> dict[str, Any]:
    """Retrieve persistent mastery estimates across concepts."""
    uid = get_active_user_id()
    where = ["s.user_id = ?"]
    params: list[Any] = [uid, uid]
    if subject_id:
        where.append("c.subject_id = ?")
        params.append(subject_id)
    if concept_id:
        where.append("c.id = ?")
        params.append(concept_id)

    rows = await db_fetch_all(
        f"""
        SELECT
            c.id AS concept_id,
            c.name AS concept_name,
            c.subject_id,
            s.name AS subject_name,
            COALESCE(m.attempts_count, 0) AS attempts_count,
            COALESCE(m.correct_count, 0) AS correct_count,
            COALESCE(m.accuracy, 0.0) AS accuracy,
            COALESCE(m.mastery_score, 0.0) AS mastery_score,
            COALESCE(m.mastery_level, 'not_started') AS mastery_level,
            COALESCE(m.current_difficulty, 'easy') AS current_difficulty,
            m.last_studied_at
        FROM concepts c
        JOIN subjects s ON s.id = c.subject_id
        LEFT JOIN student_mastery m ON m.concept_id = c.id AND m.user_id = ?
        WHERE {' AND '.join(where)}
        ORDER BY mastery_score ASC, c.name ASC
        """,
        tuple(params),
    )
    tutor_ctx = await fetch_recent_tutor_context(
        user_id=uid,
        subject_id=subject_id,
        session_limit=4,
        turn_limit=8,
    )
    return {
        "concepts": rows,
        "count": len(rows),
        "recent_tutor_discussions": tutor_ctx["student_questions"],
        "tutor_context_summary": tutor_ctx["formatted_context"],
    }


async def tool_identify_knowledge_gaps(
    *,
    subject_id: Optional[str] = None,
) -> dict[str, Any]:
    """Identify weak concepts, weak prerequisites, and under-assessed topics."""
    uid = get_active_user_id()
    gaps = await detect_knowledge_gaps(subject_id=subject_id, user_id=uid)
    tutor_ctx = await fetch_recent_tutor_context(
        user_id=uid,
        subject_id=subject_id,
        session_limit=4,
        turn_limit=6,
    )
    return {
        "gaps": gaps,
        "count": len(gaps),
        "recent_tutor_discussions": tutor_ctx["student_questions"],
    }


async def tool_get_prerequisites(
    *,
    concept_id: Optional[str] = None,
    subject_id: Optional[str] = None,
) -> dict[str, Any]:
    """Inspect prerequisite relationships for a concept or subject."""
    uid = get_active_user_id()
    if concept_id:
        concept = await db_fetch_one(
            "SELECT c.id, c.name, c.subject_id FROM concepts c JOIN subjects s ON s.id = c.subject_id WHERE c.id = ? AND s.user_id = ?",
            (concept_id, uid),
        )
        if not concept:
            raise NotFoundError(f"Concept '{concept_id}' not found")
        prereqs = await db_fetch_all(
            """
            SELECT pc.id AS prerequisite_concept_id, pc.name AS prerequisite_name,
                   cp.strength,
                   COALESCE(m.mastery_score, 0.0) AS mastery_score,
                   COALESCE(m.mastery_level, 'not_started') AS mastery_level
            FROM concept_prerequisites cp
            JOIN concepts pc ON pc.id = cp.prerequisite_concept_id
            LEFT JOIN student_mastery m ON m.concept_id = pc.id AND m.user_id = ?
            WHERE cp.concept_id = ?
            """,
            (uid, concept_id),
        )
        return {"concept": concept, "prerequisites": prereqs}

    where = "WHERE s.user_id = ? AND c.subject_id = ?" if subject_id else "WHERE s.user_id = ?"
    params: tuple[Any, ...] = (uid, subject_id) if subject_id else (uid,)
    edges = await db_fetch_all(
        f"""
        SELECT cp.id, cp.concept_id, c.name AS concept_name,
               cp.prerequisite_concept_id, pc.name AS prerequisite_name, cp.strength
        FROM concept_prerequisites cp
        JOIN concepts c ON c.id = cp.concept_id
        JOIN concepts pc ON pc.id = cp.prerequisite_concept_id
        JOIN subjects s ON s.id = c.subject_id
        {where}
        """,
        params,
    )
    return {"edges": edges, "count": len(edges)}


async def tool_recommend_learning_activity(
    *,
    subject_id: Optional[str] = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Recommend next adaptive learning activities with explanations."""
    uid = get_active_user_id()
    recs = await generate_learning_recommendations(
        subject_id=subject_id, user_id=uid, limit=min(10, max(1, int(limit))), persist=True
    )
    tutor_ctx = await fetch_recent_tutor_context(
        user_id=uid,
        subject_id=subject_id,
        session_limit=3,
        turn_limit=6,
    )
    return {
        "recommendations": recs,
        "count": len(recs),
        "recent_tutor_discussions": tutor_ctx["student_questions"],
    }


async def tool_update_learning_progress(
    *,
    concept_id: str,
    activity_type: str = "study",
    completed_recommendation_id: Optional[str] = None,
    practice_correct: Optional[bool] = None,
) -> dict[str, Any]:
    """Record completed study progress or mark a recommendation done."""
    uid = get_active_user_id()
    concept = await db_fetch_one(
        "SELECT c.id, c.subject_id, c.name FROM concepts c JOIN subjects s ON s.id = c.subject_id WHERE c.id = ? AND s.user_id = ?",
        (concept_id, uid),
    )
    if not concept:
        raise NotFoundError(f"Concept '{concept_id}' not found")

    now = now_iso()
    updated_mastery = None
    if practice_correct is not None:
        updated_mastery = await record_concept_attempt(
            concept_id=concept_id,
            subject_id=concept["subject_id"],
            is_correct=bool(practice_correct),
            user_id=uid,
        )
    else:
        existing = await db_fetch_one(
            "SELECT id FROM student_mastery WHERE user_id = ? AND concept_id = ?",
            (uid, concept_id),
        )
        if existing:
            await db_execute(
                "UPDATE student_mastery SET last_studied_at = ?, updated_at = ? WHERE id = ?",
                (now, now, existing["id"]),
            )
        else:
            await db_execute(
                """
                INSERT INTO student_mastery (
                    id, user_id, concept_id, subject_id, attempts_count, correct_count,
                    incorrect_count, accuracy, mastery_score, mastery_level,
                    current_difficulty, repeated_mistakes_count, last_studied_at, updated_at
                ) VALUES (?, ?, ?, ?, 0, 0, 0, 0.0, 0.0, 'not_started', 'easy', 0, ?, ?)
                """,
                (new_id("mst"), uid, concept_id, concept["subject_id"], now, now),
            )

    if completed_recommendation_id:
        await db_execute(
            "UPDATE learning_recommendations SET status = 'completed', completed_at = ? WHERE id = ?",
            (now, completed_recommendation_id),
        )

    return {
        "concept_id": concept_id,
        "concept_name": concept["name"],
        "activity_type": activity_type,
        "recorded_at": now,
        "mastery": updated_mastery,
    }


ToolFn = Callable[..., Awaitable[dict[str, Any]]]

ORCHESTRATOR_TOOLS: Dict[str, ToolFn] = {
    "retrieve_study_material": tool_retrieve_study_material,
    "explain_concept": tool_explain_concept,
    "generate_quiz": tool_generate_quiz,
    "evaluate_answer": tool_evaluate_answer,
    "analyse_mistakes": tool_analyse_mistakes,
    "get_student_mastery": tool_get_student_mastery,
    "identify_knowledge_gaps": tool_identify_knowledge_gaps,
    "get_prerequisites": tool_get_prerequisites,
    "recommend_learning_activity": tool_recommend_learning_activity,
    "update_learning_progress": tool_update_learning_progress,
}
