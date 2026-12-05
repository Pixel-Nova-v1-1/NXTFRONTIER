"""Nova Study FastAPI application entrypoint."""

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.auth import PasswordAuthMiddleware
from api.cors import (
    LOCALHOST_ORIGIN_REGEX,
    SameHostCORSMiddleware,
    is_allowed_by_default_policy,
)
from api.middleware import MaxBodySizeMiddleware, get_max_upload_size_bytes
from api.routers import (
    ai_system,
    assessments,
    auth,
    classroom,
    config,
    dashboard,
    history,
    knowledge,
    learning_path,
    materials,
    progress,
    settings,
    subjects,
    tutor,
    youtube,
)
from nova_study.ai.model_router import model_router
from nova_study.ai.security import redact_secrets
from nova_study.database.connection import _use_postgres
from nova_study.database.migrations import run_migrations
from nova_study.exceptions import (
    AuthenticationError,
    ConfigurationError,
    ConflictError,
    ExternalServiceError,
    FileOperationError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    NovaStudyError,
    QuotaExhaustedError,
    RateLimitError,
    UnsupportedTypeException,
)
from nova_study.utils.encryption import get_secret_from_env
from services.supabase.client import (
    close_pg_pool,
    get_pg_pool,
    is_supabase_configured,
    validate_supabase_configuration,
)
from services.supabase.storage import supabase_storage

load_dotenv()


def _parse_cors_origins(raw: str) -> list[str]:
    value = raw.strip()
    if value == "*":
        return ["*"]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


def _uses_same_host_cors(cors_origins_raw: str | None, password_set: bool) -> bool:
    return not (cors_origins_raw or "").strip() and not password_set


_cors_origins_raw = (os.getenv("CORS_ORIGINS") or "").strip() or None
_password_configured = bool(get_secret_from_env("NOVA_STUDY_PASSWORD"))
CORS_SAME_HOST_ONLY = _uses_same_host_cors(_cors_origins_raw, _password_configured)
CORS_ALLOWED_ORIGINS = (
    [] if CORS_SAME_HOST_ONLY else _parse_cors_origins(_cors_origins_raw or "*")
)
CORS_ALLOWED_ORIGIN_REGEX = LOCALHOST_ORIGIN_REGEX if CORS_SAME_HOST_ONLY else None
CORS_ALLOW_CREDENTIALS = "*" not in CORS_ALLOWED_ORIGINS and not CORS_SAME_HOST_ONLY
MAX_UPLOAD_SIZE_BYTES = get_max_upload_size_bytes()


def _cors_headers(request: Request) -> dict[str, str]:
    origin = request.headers.get("origin")
    headers: dict[str, str] = {
        "Access-Control-Allow-Methods": "*",
        "Access-Control-Allow-Headers": "*",
    }
    if CORS_ALLOW_CREDENTIALS:
        headers["Access-Control-Allow-Credentials"] = "true"

    if origin and (
        "*" in CORS_ALLOWED_ORIGINS
        or origin in CORS_ALLOWED_ORIGINS
        or (
            CORS_SAME_HOST_ONLY
            and is_allowed_by_default_policy(origin, request.headers.get("host"))
        )
    ):
        headers["Access-Control-Allow-Origin"] = origin
        headers["Vary"] = "Origin"
    return headers


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Nova Study API...")
    supa_status = validate_supabase_configuration()
    if _use_postgres() and is_supabase_configured():
        await get_pg_pool()
        supabase_storage.ensure_private_bucket()
        logger.info("Supabase PostgreSQL + pgvector + private Storage ready")
    else:
        version = await run_migrations()
        logger.info(f"SQLite schema ready at version {version} (supabase_configured={supa_status['configured']})")

    configured = model_router.configured_providers()
    if configured:
        logger.info(f"Multi-Provider AI Router ready (configured providers: {', '.join(configured)})")
    else:
        logger.warning(
            "No AI provider keys configured. Non-AI study features work normally; configure GEMINI_API_KEY, GROQ_API_KEY, or NVIDIA_API_KEY in .env for AI features."
        )
    yield
    await close_pg_pool()
    logger.info("Nova Study API shutdown complete")


app = FastAPI(
    title="Nova Study API",
    description="Adaptive AI Learning Assistant API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    PasswordAuthMiddleware,
    excluded_paths=[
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
    ],
)
app.add_middleware(MaxBodySizeMiddleware, max_body_size=MAX_UPLOAD_SIZE_BYTES)
app.add_middleware(
    SameHostCORSMiddleware,
    allow_same_host=CORS_SAME_HOST_ONLY,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_origin_regex=CORS_ALLOWED_ORIGIN_REGEX,
    allow_credentials=CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers={**(exc.headers or {}), **_cors_headers(request)},
    )


@app.exception_handler(NotFoundError)
async def not_found_handler(request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)}, headers=_cors_headers(request))


@app.exception_handler(InvalidInputError)
async def invalid_input_handler(request: Request, exc: InvalidInputError):
    return JSONResponse(status_code=400, content={"detail": str(exc)}, headers=_cors_headers(request))


@app.exception_handler(ConflictError)
async def conflict_handler(request: Request, exc: ConflictError):
    return JSONResponse(status_code=409, content={"detail": str(exc)}, headers=_cors_headers(request))


@app.exception_handler(AuthenticationError)
async def auth_error_handler(request: Request, exc: AuthenticationError):
    return JSONResponse(status_code=401, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(QuotaExhaustedError)
async def quota_handler(request: Request, exc: QuotaExhaustedError):
    return JSONResponse(status_code=429, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(RateLimitError)
async def rate_limit_handler(request: Request, exc: RateLimitError):
    return JSONResponse(status_code=429, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(ConfigurationError)
async def config_error_handler(request: Request, exc: ConfigurationError):
    return JSONResponse(status_code=422, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(UnsupportedTypeException)
async def unsupported_type_handler(request: Request, exc: UnsupportedTypeException):
    return JSONResponse(status_code=415, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(FileOperationError)
async def file_op_handler(request: Request, exc: FileOperationError):
    return JSONResponse(status_code=400, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(NetworkError)
async def network_error_handler(request: Request, exc: NetworkError):
    return JSONResponse(status_code=502, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(ExternalServiceError)
async def external_error_handler(request: Request, exc: ExternalServiceError):
    return JSONResponse(status_code=502, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


@app.exception_handler(NovaStudyError)
async def nova_study_error_handler(request: Request, exc: NovaStudyError):
    return JSONResponse(status_code=500, content={"detail": redact_secrets(exc)}, headers=_cors_headers(request))


app.include_router(auth.router, prefix="/api")
app.include_router(classroom.router, prefix="/api")
app.include_router(config.router, prefix="/api")
app.include_router(ai_system.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(subjects.router, prefix="/api")
app.include_router(materials.router, prefix="/api")
app.include_router(progress.router, prefix="/api")
app.include_router(tutor.router, prefix="/api")
app.include_router(youtube.router, prefix="/api")
app.include_router(assessments.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(learning_path.router, prefix="/api")
app.include_router(history.router, prefix="/api")
app.include_router(settings.router, prefix="/api")


@app.get("/")
async def root():
    return {"message": "Nova Study API is running", "tagline": "Learn Smarter. Adapt Faster."}


@app.get("/health")
async def health():
    return {"status": "healthy"}
