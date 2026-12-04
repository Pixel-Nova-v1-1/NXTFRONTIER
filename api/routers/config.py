"""Runtime configuration and database health endpoint for Nova Study."""

import tomllib
from pathlib import Path

from fastapi import APIRouter
from loguru import logger

from nova_study.ai.gemini_client import (
    get_gemini_embedding_model,
    get_gemini_model,
    is_gemini_configured,
)
from nova_study.ai.model_router import model_router
from nova_study.database.connection import db_fetch_one
from services.supabase.client import (
    get_supabase_anon_key,
    get_supabase_url,
    is_supabase_auth_configured,
    is_supabase_configured,
)

router = APIRouter()


def get_version() -> str:
    try:
        pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
        with open(pyproject_path, "rb") as f:
            pyproject = tomllib.load(f)
            return pyproject.get("project", {}).get("version", "1.0.0")
    except Exception as exc:
        logger.warning(f"Could not read version from pyproject.toml: {exc}")
        return "1.0.0"


@router.get("/config")
async def get_config():
    """Return runtime status, version, SQLite health, and multi-provider AI readiness."""
    db_status = "offline"
    try:
        row = await db_fetch_one("SELECT 1 AS ok")
        if row and row.get("ok") == 1:
            db_status = "online"
    except Exception as exc:
        logger.warning(f"SQLite health check failed: {exc}")

    configured_providers = model_router.configured_providers()
    supa_auth = is_supabase_auth_configured()
    return {
        "appName": "Nova Study",
        "version": get_version(),
        "dbStatus": db_status,
        "dbBackend": "supabase_postgres" if is_supabase_configured() else "sqlite",
        "supabaseConfigured": is_supabase_configured(),
        "supabaseAuthEnabled": supa_auth,
        # Strictly publishable/public values only; never expose service-role or DB URL
        "supabaseUrl": get_supabase_url() if supa_auth else None,
        "supabaseAnonKey": get_supabase_anon_key() if supa_auth else None,
        "geminiConfigured": is_gemini_configured(),
        "geminiModel": get_gemini_model(),
        "geminiEmbeddingModel": get_gemini_embedding_model(),
        "aiConfigured": len(configured_providers) > 0,
        "configuredProviders": configured_providers,
    }
