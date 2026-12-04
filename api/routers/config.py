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
    return {
        "appName": "Nova Study",
        "version": get_version(),
        "dbStatus": db_status,
        "geminiConfigured": is_gemini_configured(),
        "geminiModel": get_gemini_model(),
        "geminiEmbeddingModel": get_gemini_embedding_model(),
        "aiConfigured": len(configured_providers) > 0,
        "configuredProviders": configured_providers,
    }
