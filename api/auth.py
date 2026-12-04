"""Authentication middleware supporting Supabase Auth JWTs and optional password fallback."""

import secrets
from typing import Optional

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from nova_study.config import DEFAULT_USER_ID
from nova_study.exceptions import AuthenticationError
from nova_study.utils.encryption import get_secret_from_env
from services.supabase.auth import ACTIVE_USER_ID, verify_supabase_token
from services.supabase.client import is_supabase_auth_configured


class PasswordAuthMiddleware(BaseHTTPMiddleware):
    """Enforce Supabase JWT authentication when configured, or NOVA_STUDY_PASSWORD otherwise."""

    def __init__(
        self, app: ASGIApp, excluded_paths: Optional[list[str]] = None
    ) -> None:
        super().__init__(app)
        self.password = get_secret_from_env("NOVA_STUDY_PASSWORD")
        self.excluded_paths: list[str] = excluded_paths or [
            "/",
            "/health",
            "/docs",
            "/openapi.json",
            "/redoc",
            "/api/auth/status",
            "/api/auth/login",
            "/api/auth/signup",
            "/api/config",
            "/api/classroom/oauth/callback",
        ]

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.url.path in self.excluded_paths or request.method == "OPTIONS":
            return await call_next(request)

        # Primary multi-user mode: Supabase Auth JWT verification
        if is_supabase_auth_configured():
            auth_header = request.headers.get("Authorization")
            if not auth_header:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing authorization header"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            try:
                scheme, credentials = auth_header.split(" ", 1)
                if scheme.lower() != "bearer" or not credentials.strip():
                    raise ValueError("Invalid authentication scheme")
                user = await verify_supabase_token(credentials.strip())
            except ValueError:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid authorization header format"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            except AuthenticationError as exc:
                return JSONResponse(
                    status_code=401,
                    content={"detail": str(exc)},
                    headers={"WWW-Authenticate": "Bearer"},
                )

            tok = ACTIVE_USER_ID.set(user.id)
            request.state.user = user
            try:
                return await call_next(request)
            finally:
                ACTIVE_USER_ID.reset(tok)

        # Offline single-tenant mode (SQLite unit tests / optional local password)
        tok = ACTIVE_USER_ID.set(DEFAULT_USER_ID)
        try:
            if not self.password:
                return await call_next(request)

            auth_header = request.headers.get("Authorization")
            if not auth_header:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing authorization header"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            try:
                scheme, credentials = auth_header.split(" ", 1)
                if scheme.lower() != "bearer":
                    raise ValueError("Invalid authentication scheme")
            except ValueError:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid authorization header format"},
                    headers={"WWW-Authenticate": "Bearer"},
                )

            if not secrets.compare_digest(
                credentials.encode("latin-1"), self.password.encode("utf-8")
            ):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid password"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            return await call_next(request)
        finally:
            ACTIVE_USER_ID.reset(tok)
