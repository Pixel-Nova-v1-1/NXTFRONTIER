"""Essential student profile and application settings router."""

from fastapi import APIRouter

from api.models import SettingsUpdateRequest
from nova_study.ai.gemini_client import (
    get_gemini_embedding_model,
    get_gemini_model,
    is_gemini_configured,
)
from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import db_execute, db_fetch_one, now_iso
from nova_study.exceptions import NotFoundError

router = APIRouter(tags=["settings"])


@router.get("/settings")
async def get_settings():
    """Return student profile preferences and backend AI status (never exposes API keys)."""
    user = await db_fetch_one("SELECT * FROM users WHERE id = ?", (DEFAULT_USER_ID,))
    if not user:
        raise NotFoundError("Student profile not found")

    return {
        "profile": {
            "id": user["id"],
            "name": user["name"],
            "email": user.get("email"),
            "study_goal": user["study_goal"],
            "preferred_difficulty": user["preferred_difficulty"],
            "daily_target_minutes": user["daily_target_minutes"],
        },
        "ai": {
            "provider": "Google Gemini (Free-Tier Optimized)",
            "configured": is_gemini_configured(),
            "model": get_gemini_model(),
            "embedding_model": get_gemini_embedding_model(),
        },
    }


@router.put("/settings")
async def update_settings(payload: SettingsUpdateRequest):
    """Update student profile preferences."""
    user = await db_fetch_one("SELECT * FROM users WHERE id = ?", (DEFAULT_USER_ID,))
    if not user:
        raise NotFoundError("Student profile not found")

    name = payload.name.strip() if payload.name is not None else user["name"]
    email = payload.email.strip() if payload.email is not None else user.get("email")
    study_goal = payload.study_goal.strip() if payload.study_goal is not None else user["study_goal"]
    preferred_difficulty = payload.preferred_difficulty or user["preferred_difficulty"]
    daily_target_minutes = (
        payload.daily_target_minutes
        if payload.daily_target_minutes is not None
        else user["daily_target_minutes"]
    )

    await db_execute(
        """
        UPDATE users
        SET name = ?, email = ?, study_goal = ?, preferred_difficulty = ?,
            daily_target_minutes = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            name,
            email or None,
            study_goal,
            preferred_difficulty,
            daily_target_minutes,
            now_iso(),
            DEFAULT_USER_ID,
        ),
    )
    return await get_settings()
