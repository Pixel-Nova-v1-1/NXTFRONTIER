"""Essential student profile and multi-provider AI status router."""

from fastapi import APIRouter

from api.models import SettingsUpdateRequest
from nova_study.ai.gemini_client import get_gemini_embedding_model, get_gemini_model
from nova_study.ai.model_router import model_router
from nova_study.ai.usage_tracker import get_usage_summary
from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import db_execute, db_fetch_one, now_iso
from nova_study.exceptions import NotFoundError

router = APIRouter(tags=["settings"])


@router.get("/settings")
async def get_settings():
    """Return student profile preferences and multi-provider AI status (never exposes API keys)."""
    user = await db_fetch_one("SELECT * FROM users WHERE id = ?", (DEFAULT_USER_ID,))
    if not user:
        raise NotFoundError("Student profile not found")

    routing = model_router.get_routing_status()
    usage = await get_usage_summary(limit_recent=10)
    configured = routing["configured_providers"]
    provider_labels = {
        "gemini": "Google Gemini",
        "groq": "GroqCloud",
        "nvidia": "NVIDIA NIM",
    }
    active_summary = (
        " + ".join(provider_labels.get(p, p) for p in configured)
        if configured
        else "No AI Providers Configured"
    )
    primary_tutor = (
        routing["task_routing"].get("rag_qa", {}).get("selected_primary")
        or get_gemini_model()
    )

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
            "provider": f"Multi-Provider Router ({active_summary})",
            "configured": len(configured) > 0,
            "model": primary_tutor,
            "embedding_model": (
                routing["task_routing"].get("document_embedding", {}).get("selected_primary")
                or get_gemini_embedding_model()
            ),
            "routing_mode": routing["routing_mode"],
            "fallback_enabled": routing["fallback_enabled"],
            "configured_providers": configured,
            "providers": routing["providers"],
            "task_routing": routing["task_routing"],
            "usage_by_provider": usage["by_provider"],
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
