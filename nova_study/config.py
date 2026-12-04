"""Central configuration for Nova Study."""

import os
from pathlib import Path

DATA_FOLDER = os.environ.get("NOVA_STUDY_DATA_DIR", "./data").strip() or "./data"
os.makedirs(DATA_FOLDER, exist_ok=True)

UPLOADS_FOLDER = str(Path(DATA_FOLDER) / "uploads")
os.makedirs(UPLOADS_FOLDER, exist_ok=True)

DATABASE_PATH = (
    os.environ.get("DATABASE_PATH", "").strip()
    or str(Path(DATA_FOLDER) / "nova_study.db")
)
Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)

TIKTOKEN_CACHE_DIR = (
    os.environ.get("TIKTOKEN_CACHE_DIR", "").strip()
    or str(Path(DATA_FOLDER) / "tiktoken-cache")
)
os.makedirs(TIKTOKEN_CACHE_DIR, exist_ok=True)

# Gemini configuration (free-tier friendly defaults; never hardcode models elsewhere)
GEMINI_API_KEY = (
    os.environ.get("GEMINI_API_KEY", "").strip()
    or os.environ.get("GOOGLE_API_KEY", "").strip()
)
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
GEMINI_EMBEDDING_MODEL = (
    os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001").strip()
    or "gemini-embedding-001"
)
GEMINI_TIMEOUT_SECONDS = int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "30") or "30")
GEMINI_MAX_RETRIES = int(os.environ.get("GEMINI_MAX_RETRIES", "3") or "3")
GEMINI_MAX_OUTPUT_TOKENS = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "2048") or "2048")

# Agent orchestrator limits
AGENT_MAX_TOOL_CALLS = int(os.environ.get("AGENT_MAX_TOOL_CALLS", "4") or "4")
AGENT_TOOL_TIMEOUT_SECONDS = int(os.environ.get("AGENT_TOOL_TIMEOUT_SECONDS", "20") or "20")

# Chunking & retrieval configuration
CHUNK_SIZE = int(os.environ.get("NOVA_STUDY_CHUNK_SIZE", "400") or "400")
CHUNK_OVERLAP = int(os.environ.get("NOVA_STUDY_CHUNK_OVERLAP", "60") or "60")
MIN_CHUNK_SIZE = int(os.environ.get("NOVA_STUDY_MIN_CHUNK_SIZE", "8") or "8")
MAX_RETRIEVED_CHUNKS = int(os.environ.get("MAX_RETRIEVED_CHUNKS", "5") or "5")

# Upload size cap (MB)
DEFAULT_MAX_UPLOAD_SIZE_MB = int(os.environ.get("NOVA_STUDY_MAX_UPLOAD_SIZE_MB", "50") or "50")

DEFAULT_USER_ID = "student_default"
