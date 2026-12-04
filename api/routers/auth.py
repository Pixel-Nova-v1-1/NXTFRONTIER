"""Authentication status endpoint for Nova Study."""

from fastapi import APIRouter

from nova_study.utils.encryption import get_secret_from_env

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/status")
async def get_auth_status():
    """Return whether password authentication is enabled."""
    auth_enabled = bool(get_secret_from_env("NOVA_STUDY_PASSWORD"))
    return {
        "auth_enabled": auth_enabled,
        "message": "Authentication is required"
        if auth_enabled
        else "Authentication is disabled",
    }
