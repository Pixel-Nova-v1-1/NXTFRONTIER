"""Knowledge map, concept mastery, prerequisite graph, and knowledge-gap router."""

from typing import Optional

from fastapi import APIRouter, Query

from api.models import MindMapExpandNodeRequest, MindMapGenerateRequest
from nova_study.database.connection import db_fetch_all, get_active_user_id
from nova_study.learning.gap_detector import analyze_mistakes_with_gemini, detect_knowledge_gaps
from nova_study.learning.mind_map import (
    delete_mind_map,
    expand_mind_map_node,
    generate_mind_map,
    get_mind_map,
    list_mind_maps,
)

router = APIRouter(tags=["knowledge"])


@router.get("/knowledge-map")
async def get_knowledge_map(subject_id: Optional[str] = Query(None)):
    """Return concept-level mastery, prerequisite relationships, and detected knowledge gaps."""
    uid = get_active_user_id()
    where_sub = "WHERE s.user_id = ? AND c.subject_id = ?" if subject_id else "WHERE s.user_id = ?"
    params = (uid, uid, subject_id) if subject_id else (uid, uid)

    concepts = await db_fetch_all(
        f"""
        SELECT
            c.id,
            c.subject_id,
            s.name AS subject_name,
            c.name,
            c.description,
            c.difficulty,
            COALESCE(sm.attempts_count, 0) AS attempts_count,
            COALESCE(sm.correct_count, 0) AS correct_count,
            COALESCE(sm.incorrect_count, 0) AS incorrect_count,
            COALESCE(sm.accuracy, 0.0) AS accuracy,
            COALESCE(sm.mastery_score, 0.0) AS mastery_score,
            COALESCE(sm.mastery_level, 'not_started') AS mastery_level,
            COALESCE(sm.current_difficulty, 'easy') AS current_difficulty,
            COALESCE(sm.repeated_mistakes_count, 0) AS repeated_mistakes_count,
            sm.last_studied_at
        FROM concepts c
        JOIN subjects s ON s.id = c.subject_id
        LEFT JOIN student_mastery sm ON sm.concept_id = c.id AND sm.user_id = ?
        {where_sub}
        ORDER BY mastery_score ASC, c.name ASC
        """,
        params,
    )

    edge_where = "WHERE s.user_id = ? AND c.subject_id = ?" if subject_id else "WHERE s.user_id = ?"
    edge_params = (uid, subject_id) if subject_id else (uid,)
    prerequisites = await db_fetch_all(
        f"""
        SELECT cp.id, cp.concept_id, c.name AS concept_name,
               cp.prerequisite_concept_id, pc.name AS prerequisite_name, cp.strength
        FROM concept_prerequisites cp
        JOIN concepts c ON c.id = cp.concept_id
        JOIN concepts pc ON pc.id = cp.prerequisite_concept_id
        JOIN subjects s ON s.id = c.subject_id
        {edge_where}
        """,
        edge_params,
    )

    gaps = await detect_knowledge_gaps(subject_id=subject_id, user_id=uid)

    strong = [c for c in concepts if c["mastery_level"] == "mastered"]
    developing = [c for c in concepts if c["mastery_level"] == "developing"]
    weak = [c for c in concepts if c["mastery_level"] == "weak"]
    unstarted = [c for c in concepts if c["mastery_level"] == "not_started"]

    return {
        "summary": {
            "total_concepts": len(concepts),
            "mastered": len(strong),
            "developing": len(developing),
            "weak": len(weak),
            "not_started": len(unstarted),
        },
        "concepts": concepts,
        "prerequisites": prerequisites,
        "gaps": gaps,
    }


@router.get("/knowledge-map/mistakes")
async def get_mistake_analysis(
    subject_id: str = Query(...),
    concept_id: Optional[str] = Query(None),
    semantic: bool = Query(False),
):
    """Return mistake patterns and optional Gemini semantic misconception summary."""
    uid = get_active_user_id()
    if semantic:
        return await analyze_mistakes_with_gemini(
            subject_id=subject_id, concept_id=concept_id, user_id=uid
        )
    where = "WHERE m.user_id = ? AND m.subject_id = ?"
    params: list[str] = [uid, subject_id]
    if concept_id:
        where += " AND m.concept_id = ?"
        params.append(concept_id)
    rows = await db_fetch_all(
        f"""
        SELECT m.*, c.name AS concept_name
        FROM mistake_records m
        JOIN concepts c ON c.id = m.concept_id
        {where}
        ORDER BY m.occurrence_count DESC, m.last_seen_at DESC
        """,
        tuple(params),
    )
    return {"total_records": len(rows), "patterns": rows}


@router.get("/mind-maps")
async def get_mind_maps(
    subject_id: Optional[str] = Query(None),
    material_id: Optional[str] = Query(None),
):
    """List saved NotebookLM-style mind maps filtered by subject or study material."""
    return await list_mind_maps(
        subject_id=subject_id,
        material_id=material_id,
        user_id=get_active_user_id(),
    )


@router.post("/mind-maps/topics")
async def extract_mind_map_topics(payload: MindMapGenerateRequest):
    """Extract topic labels for recommendations without saving a mind map."""
    return await generate_mind_map(
        subject_id=payload.subject_id,
        material_id=payload.material_id,
        focus_topic=payload.focus_topic,
        user_id=get_active_user_id(),
        operation_id=payload.operation_id,
        persist=False,
    )


@router.post("/mind-maps/generate")
async def create_mind_map(payload: MindMapGenerateRequest):
    """Generate and persist a hierarchical mind map grounded in uploaded study materials."""
    return await generate_mind_map(
        subject_id=payload.subject_id,
        material_id=payload.material_id,
        focus_topic=payload.focus_topic,
        user_id=get_active_user_id(),
        operation_id=payload.operation_id,
    )


@router.get("/mind-maps/{mind_map_id}")
async def read_mind_map(mind_map_id: str):
    """Fetch a saved mind map with its full node tree."""
    return await get_mind_map(mind_map_id, user_id=get_active_user_id())


@router.post("/mind-maps/{mind_map_id}/expand")
async def expand_mind_map(mind_map_id: str, payload: MindMapExpandNodeRequest):
    """Expand a specific node in a saved mind map with 2-4 grounded sub-branches."""
    return await expand_mind_map_node(
        mind_map_id=mind_map_id,
        node_id=payload.node_id,
        user_id=get_active_user_id(),
        operation_id=payload.operation_id,
    )


@router.delete("/mind-maps/{mind_map_id}")
async def remove_mind_map(mind_map_id: str):
    """Delete a saved mind map."""
    return await delete_mind_map(mind_map_id, user_id=get_active_user_id())
