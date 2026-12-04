"""Authentication endpoints for Supabase Auth and legacy password fallback."""

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from nova_study.utils.encryption import get_secret_from_env
from services.supabase.auth import (
    AuthenticatedUser,
    get_current_user,
    login_with_email,
    signup_with_email,
)
from services.supabase.client import is_supabase_auth_configured

router = APIRouter(prefix="/auth", tags=["auth"])


class EmailSignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=6, max_length=200)
    display_name: Optional[str] = Field(default=None, max_length=120)


class EmailLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=1, max_length=200)


@router.get("/status")
async def get_auth_status():
    """Return active authentication mode and whether login is required."""
    supabase_auth = is_supabase_auth_configured()
    password_auth = bool(get_secret_from_env("NOVA_STUDY_PASSWORD"))
    auth_mode = "supabase" if supabase_auth else ("password" if password_auth else "none")
    auth_enabled = supabase_auth or password_auth
    return {
        "auth_enabled": auth_enabled,
        "auth_mode": auth_mode,
        "message": (
            "Supabase authentication is enabled"
            if supabase_auth
            else ("Password authentication is required" if password_auth else "Authentication is disabled")
        ),
    }


@router.post("/signup")
async def auth_signup(payload: EmailSignupRequest):
    """Register a new Nova Study user account via Supabase Auth."""
    return await signup_with_email(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
    )


@router.post("/login")
async def auth_login(payload: EmailLoginRequest):
    """Sign in an existing Nova Study user via Supabase Auth."""
    return await login_with_email(email=payload.email, password=payload.password)


@router.get("/me")
async def auth_me(user: AuthenticatedUser = Depends(get_current_user)):
    """Return the currently authenticated user's identity."""
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
    }
