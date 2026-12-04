"""Shared retrieval of saved AI Tutor conversation text for mastery assessment & adaptive context."""

import json
from typing import Any, Optional

from nova_study.ai.security import sanitize_untrusted_document_text
from nova_study.database.connection import db_fetch_all


async def fetch_recent_tutor_context(
    *,
    user_id: str,
    subject_id: Optional[str] = None,
    material_id: Optional[str] = None,
    exclude_session_id: Optional[str] = None,
    session_limit: int = 5,
    turn_limit: int = 10,
) -> dict[str, Any]:
    """Load recent saved AI Tutor exchanges as bounded context for mastery/gap/quiz synthesis."""
    where = ["user_id = ?"]
    params: list[Any] = [user_id]
    if subject_id:
        where.append("subject_id = ?")
        params.append(subject_id)
    if material_id:
        where.append("material_id = ?")
        params.append(material_id)
    if exclude_session_id:
        where.append("id <> ?")
        params.append(exclude_session_id)

    params.append(max(1, min(15, int(session_limit))))

    rows = await db_fetch_all(
        f"""
        SELECT id, subject_id, material_id, title, messages_json, updated_at
        FROM learning_sessions
        WHERE {' AND '.join(where)}
        ORDER BY updated_at DESC
        LIMIT ?
        """,
        tuple(params),
    )

    turns: list[dict[str, str]] = []
    student_questions: list[str] = []

    for r in rows:
        try:
            msgs = json.loads(r.get("messages_json") or "[]")
        except Exception:
            msgs = []
        if not isinstance(msgs, list):
            continue
        sess_title = str(r.get("title") or "Tutor session")
        for msg in msgs[-6:]:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role") or "").strip().lower()
            content = str(msg.get("content") or "").strip()
            if role not in ("user", "assistant") or not content:
                continue
            safe_content = sanitize_untrusted_document_text(content, max_chars=360)
            turns.append(
                {
                    "session_id": str(r["id"]),
                    "session_title": sess_title,
                    "role": role,
                    "content": safe_content,
                }
            )
            if role == "user":
                student_questions.append(safe_content[:220])
            if len(turns) >= turn_limit:
                break
        if len(turns) >= turn_limit:
            break

    formatted_lines = [
        f"[{t['session_title']}] {t['role'].upper()}: {t['content']}"
        for t in turns
    ]
    return {
        "sessions_count": len(rows),
        "turns": turns,
        "student_questions": student_questions[:8],
        "formatted_context": "\n".join(formatted_lines),
    }
