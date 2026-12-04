"""Supabase Auth verification, request-scoped user identity, and profile sync."""

import contextvars
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Request
from loguru import logger

from nova_study.ai.security import redact_secrets
from nova_study.config import DEFAULT_USER_ID
from nova_study.exceptions import AuthenticationError, InvalidInputError
from services.supabase.client import (
    get_pg_pool,
    get_supabase_admin_client,
    get_supabase_anon_client,
    is_supabase_auth_configured,
    is_supabase_configured,
)

# Request-scoped active user ID so shared learning services remain multi-user isolated
ACTIVE_USER_ID: contextvars.ContextVar[str] = contextvars.ContextVar(
    "nova_study_active_user_id",
    default=DEFAULT_USER_ID,
)


def get_active_user_id() -> str:
    """Return the authenticated user's UUID in Supabase mode, or DEFAULT_USER_ID in offline test mode."""
    return ACTIVE_USER_ID.get()


@dataclass
class AuthenticatedUser:
    id: str
    email: Optional[str]
    display_name: str
    access_token: Optional[str] = None


def extract_bearer_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        return None
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


async def verify_supabase_token(access_token: str) -> AuthenticatedUser:
    """Verify a Supabase JWT via Supabase Auth API and ensure user profile rows exist."""
    if not access_token:
        raise AuthenticationError("Missing bearer access token.")

    try:
        client = get_supabase_admin_client()
        user_resp = client.auth.get_user(access_token)
        supa_user = getattr(user_resp, "user", None)
        if not supa_user or not getattr(supa_user, "id", None):
            raise AuthenticationError("Invalid or expired Supabase session token.")

        uid = str(supa_user.id)
        email = getattr(supa_user, "email", None)
        meta = getattr(supa_user, "user_metadata", None) or {}
        display_name = (
            str(meta.get("display_name") or meta.get("full_name") or "")
            or (email.split("@")[0] if email else "Student")
        )
        await ensure_user_profile(uid, display_name=display_name, email=email)
        return AuthenticatedUser(
            id=uid,
            email=email,
            display_name=display_name,
            access_token=access_token,
        )
    except AuthenticationError:
        raise
    except Exception as exc:
        logger.warning(f"Supabase token verification failed: {redact_secrets(exc)}")
        raise AuthenticationError("Invalid or expired authentication token.") from exc


async def ensure_user_profile(
    user_id: str,
    *,
    display_name: str = "Student",
    email: Optional[str] = None,
) -> None:
    """Ensure profiles and learner_profiles rows exist for an authenticated Supabase user."""
    if not is_supabase_configured():
        return
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO public.profiles (id, display_name)
                VALUES (%s::uuid, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (user_id, display_name[:120] or "Student"),
            )
            await cur.execute(
                """
                INSERT INTO public.learner_profiles (user_id, name, email)
                VALUES (%s::uuid, %s, %s)
                ON CONFLICT (user_id) DO NOTHING
                """,
                (user_id, display_name[:120] or "Student", email),
            )
        await conn.commit()


async def get_current_user(request: Request) -> AuthenticatedUser:
    """FastAPI dependency enforcing Supabase Auth when configured, or offline default user otherwise."""
    if not is_supabase_auth_configured():
        ACTIVE_USER_ID.set(DEFAULT_USER_ID)
        return AuthenticatedUser(
            id=DEFAULT_USER_ID,
            email=None,
            display_name="Student",
            access_token=None,
        )

    token = extract_bearer_token(request)
    if not token:
        raise AuthenticationError("Authentication required. Please sign in with your Nova Study account.")

    user = await verify_supabase_token(token)
    ACTIVE_USER_ID.set(user.id)
    return user


async def require_user_id(user: AuthenticatedUser = Depends(get_current_user)) -> str:
    return user.id


async def signup_with_email(email: str, password: str, display_name: Optional[str] = None) -> dict:
    """Create a Supabase Auth user cleanly via admin or anon client."""
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        raise InvalidInputError("Please enter a valid email address.")
    if not password or len(password) < 6:
        raise InvalidInputError("Password must be at least 6 characters long.")

    name = (display_name or "").strip() or clean_email.split("@")[0]
    anon = get_supabase_anon_client()
    try:
        res = anon.auth.sign_up(
            {
                "email": clean_email,
                "password": password,
                "options": {"data": {"display_name": name}},
            }
        )
        session = getattr(res, "session", None)
        user = getattr(res, "user", None)
        if user and getattr(user, "id", None) and is_supabase_configured():
            await ensure_user_profile(str(user.id), display_name=name, email=clean_email)
        return {
            "user": {
                "id": str(user.id) if user else None,
                "email": clean_email,
                "display_name": name,
            },
            "access_token": session.access_token if session else None,
            "refresh_token": session.refresh_token if session else None,
            "email_confirmation_required": session is None,
        }
    except Exception as exc:
        raise AuthenticationError(f"Signup failed: {redact_secrets(exc)}") from exc


async def login_with_email(email: str, password: str) -> dict:
    """Authenticate an existing Supabase Auth user and return session tokens."""
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        raise InvalidInputError("Email and password are required.")

    anon = get_supabase_anon_client()
    try:
        res = anon.auth.sign_in_with_password({"email": clean_email, "password": password})
        session = getattr(res, "session", None)
        user = getattr(res, "user", None)
        if not session or not user:
            raise AuthenticationError("Invalid email or password.")

        uid = str(user.id)
        meta = getattr(user, "user_metadata", None) or {}
        display_name = str(meta.get("display_name") or clean_email.split("@")[0])
        if is_supabase_configured():
            await ensure_user_profile(uid, display_name=display_name, email=clean_email)

        return {
            "user": {
                "id": uid,
                "email": getattr(user, "email", clean_email),
                "display_name": display_name,
            },
            "access_token": session.access_token,
            "refresh_token": session.refresh_token,
            "expires_in": getattr(session, "expires_in", 3600),
        }
    except AuthenticationError:
        raise
    except Exception as exc:
        raise AuthenticationError(f"Login failed: {redact_secrets(exc)}") from exc
