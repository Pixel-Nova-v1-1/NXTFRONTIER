"""AI Tutor router connected to the Single Central Agent Orchestrator."""

import json
from typing import Optional

from fastapi import APIRouter, Query

from api.models import TutorMessageRequest
from nova_study.ai.orchestrator import orchestrator
from nova_study.database.connection import (
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
)
from nova_study.exceptions import NotFoundError

router = APIRouter(tags=["tutor"])


@router.post("/tutor/message")
async def send_tutor_message(payload: TutorMessageRequest):
    """Send a student question or instruction to the central AI Tutor orchestrator."""
    return await orchestrator.handle_message(
        message=payload.message,
        subject_id=payload.subject_id,
        material_id=payload.material_id,
        session_id=payload.session_id,
        explanation_depth=payload.explanation_depth,
        user_id=get_active_user_id(),
        operation_id=payload.operation_id,
    )


@router.get("/tutor/sessions")
async def list_tutor_sessions(subject_id: Optional[str] = Query(None)):
    """List saved AI Tutor learning sessions."""
    uid = get_active_user_id()
    where = "WHERE ls.user_id = ?"
    params: list[str] = [uid]
    if subject_id:
        where += " AND ls.subject_id = ?"
        params.append(subject_id)

    rows = await db_fetch_all(
        f"""
        SELECT ls.id, ls.subject_id, s.name AS subject_name, ls.material_id,
               ls.title, ls.explanation_depth, ls.created_at, ls.updated_at,
               ls.messages_json
        FROM learning_sessions ls
        LEFT JOIN subjects s ON s.id = ls.subject_id
        {where}
        ORDER BY ls.updated_at DESC
        LIMIT 30
        """,
        tuple(params),
    )
    results = []
    for r in rows:
        try:
            msgs = json.loads(r.get("messages_json") or "[]")
        except Exception:
            msgs = []
        results.append(
            {
                "id": r["id"],
                "subject_id": r["subject_id"],
                "subject_name": r["subject_name"],
                "material_id": r.get("material_id") or r.get("document_id"),
                "title": r["title"],
                "explanation_depth": r["explanation_depth"],
                "message_count": len(msgs),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return results


@router.get("/tutor/sessions/{session_id}")
async def get_tutor_session(session_id: str):
    """Fetch a single AI Tutor session with full message history and citations."""
    uid = get_active_user_id()
    row = await db_fetch_one(
        """
        SELECT ls.*, s.name AS subject_name
        FROM learning_sessions ls
        LEFT JOIN subjects s ON s.id = ls.subject_id
        WHERE ls.id = ? AND ls.user_id = ?
        """,
        (session_id, uid),
    )
    if not row:
        raise NotFoundError(f"Tutor session '{session_id}' not found")
    try:
        messages = json.loads(row.get("messages_json") or "[]")
    except Exception:
        messages = []
    return {
        "id": row["id"],
        "subject_id": row["subject_id"],
        "subject_name": row["subject_name"],
        "material_id": row.get("material_id") or row.get("document_id"),
        "title": row["title"],
        "explanation_depth": row["explanation_depth"],
        "messages": messages,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.delete("/tutor/sessions/{session_id}")
async def delete_tutor_session(session_id: str):
    uid = get_active_user_id()
    existing = await db_fetch_one(
        "SELECT id FROM learning_sessions WHERE id = ? AND user_id = ?",
        (session_id, uid),
    )
    if not existing:
        raise NotFoundError(f"Tutor session '{session_id}' not found")
    await db_execute("DELETE FROM learning_sessions WHERE id = ? AND user_id = ?", (session_id, uid))
    return {"deleted": True, "id": session_id}
