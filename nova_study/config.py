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

# Gemini configuration (backend-only; never expose keys)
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
GEMINI_MAX_RETRIES = int(os.environ.get("GEMINI_MAX_RETRIES", "2") or "2")
GEMINI_MAX_OUTPUT_TOKENS = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "2048") or "2048")

# GroqCloud configuration (backend-only)
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_BASE_URL = (
    os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip().rstrip("/")
    or "https://api.groq.com/openai/v1"
)
GROQ_MODEL = os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b").strip() or "qwen/qwen3.8-27b"
GROQ_REASONING_MODEL = (
    os.environ.get("GROQ_REASONING_MODEL", "openai/gpt-oss-120b").strip()
    or "openai/gpt-oss-120b"
)
GROQ_SECONDARY_MODEL = (
    os.environ.get("GROQ_SECONDARY_MODEL", "openai/gpt-oss-20b").strip()
    or "openai/gpt-oss-20b"
)

# NVIDIA NIM configuration (backend-only)
NVIDIA_API_KEY = os.environ.get("NVIDIA_API_KEY", "").strip()
NVIDIA_BASE_URL = (
    os.environ.get("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").strip().rstrip("/")
    or "https://integrate.api.nvidia.com/v1"
)
NVIDIA_MODEL = (
    os.environ.get("NVIDIA_MODEL", "nvidia/nemotron-3.5-bolt-e4b").strip()
    or "nvidia/nemotron-3.5-bolt-e4b"
)
NVIDIA_REASONING_MODEL = (
    os.environ.get("NVIDIA_REASONING_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b").strip()
    or "nvidia/nemotron-3.5-super-vl-120b-a12b"
)
NVIDIA_EMBEDDING_MODEL = (
    os.environ.get("NVIDIA_EMBEDDING_MODEL", "nvidia/nemotron-3.5-embed-1b").strip()
    or "nvidia/nemotron-3.5-embed-1b"
)
NVIDIA_PARSE_MODEL = (
    os.environ.get("NVIDIA_PARSE_MODEL", "nvidia/nemotron-3.5-parse").strip()
    or "nvidia/nemotron-3.5-parse"
)
NVIDIA_PARSE_URL = (
    os.environ.get(
        "NVIDIA_PARSE_URL",
        "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-parse/parse",
    )
    .strip()
    .rstrip("/")
    or "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-parse/parse"
)

# Central AI routing & usage controls
AI_PRIMARY_PROVIDER = os.environ.get("AI_PRIMARY_PROVIDER", "auto").strip().lower() or "auto"
AI_FALLBACK_ENABLED = os.environ.get("AI_FALLBACK_ENABLED", "true").strip().lower() not in ("0", "false", "no")
AI_ROUTING_MODE = os.environ.get("AI_ROUTING_MODE", "automatic").strip().lower() or "automatic"
AI_EMBEDDING_PROVIDER = os.environ.get("AI_EMBEDDING_PROVIDER", "auto").strip().lower() or "auto"
AI_ENABLE_RERANKING = os.environ.get("AI_ENABLE_RERANKING", "false").strip().lower() in ("1", "true", "yes")
AI_MAX_RETRIES = int(os.environ.get("AI_MAX_RETRIES", "2") or "2")
AI_REQUEST_TIMEOUT = int(os.environ.get("AI_REQUEST_TIMEOUT", "45") or "45")
AI_MAX_TOOL_CALLS = int(
    os.environ.get("AI_MAX_TOOL_CALLS", "").strip()
    or os.environ.get("AGENT_MAX_TOOL_CALLS", "5")
    or "5"
)
AI_MAX_OUTPUT_TOKENS = int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "2048") or "2048")
AI_USER_RATE_LIMIT_RPM = int(os.environ.get("AI_USER_RATE_LIMIT_RPM", "30") or "30")
AI_ENABLE_CACHING = os.environ.get("AI_ENABLE_CACHING", "true").strip().lower() not in ("0", "false", "no")
AI_ENABLE_USAGE_TRACKING = os.environ.get("AI_ENABLE_USAGE_TRACKING", "true").strip().lower() not in ("0", "false", "no")

# Agent orchestrator limits
AGENT_MAX_TOOL_CALLS = AI_MAX_TOOL_CALLS
AGENT_TOOL_TIMEOUT_SECONDS = int(os.environ.get("AGENT_TOOL_TIMEOUT_SECONDS", "25") or "25")

# Chunking & retrieval configuration
CHUNK_SIZE = int(os.environ.get("NOVA_STUDY_CHUNK_SIZE", "400") or "400")
CHUNK_OVERLAP = int(os.environ.get("NOVA_STUDY_CHUNK_OVERLAP", "60") or "60")
MIN_CHUNK_SIZE = int(os.environ.get("NOVA_STUDY_MIN_CHUNK_SIZE", "8") or "8")
MAX_RETRIEVED_CHUNKS = int(os.environ.get("MAX_RETRIEVED_CHUNKS", "5") or "5")

# Upload size cap (MB)
DEFAULT_MAX_UPLOAD_SIZE_MB = int(os.environ.get("NOVA_STUDY_MAX_UPLOAD_SIZE_MB", "50") or "50")

# Supabase configuration (service role & DB URL are strictly backend-only)
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
SUPABASE_DB_URL = os.environ.get("SUPABASE_DB_URL", "").strip()
SUPABASE_STORAGE_BUCKET = os.environ.get("SUPABASE_STORAGE_BUCKET", "user-documents").strip() or "user-documents"
SUPABASE_ENABLE_COMPRESSION = (
    os.environ.get("SUPABASE_ENABLE_COMPRESSION", "true").strip().lower() not in ("0", "false", "no")
)
SUPABASE_SIGNED_URL_TTL_SECONDS = int(os.environ.get("SUPABASE_SIGNED_URL_TTL_SECONDS", "300") or "300")
SUPABASE_EMBEDDING_DIMENSION = int(os.environ.get("SUPABASE_EMBEDDING_DIMENSION", "3072") or "3072")

DEFAULT_USER_ID = "student_default"
