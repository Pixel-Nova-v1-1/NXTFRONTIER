"""Pytest configuration ensuring automated tests never touch live API keys unless explicitly enabled."""

import os
import sys
from pathlib import Path

import pytest

# Prevent load_dotenv() in api.main from loading live .env keys during automated test runs
if os.environ.get("RUN_LIVE_AI_TESTS") != "1":
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["GOOGLE_API_KEY"] = ""
    os.environ["GROQ_API_KEY"] = ""
    os.environ["NVIDIA_API_KEY"] = ""

if os.environ.get("RUN_LIVE_SUPABASE_TESTS") != "1":
    os.environ["NOVA_STUDY_FORCE_SQLITE"] = "1"
    os.environ["SUPABASE_URL"] = ""
    os.environ["SUPABASE_ANON_KEY"] = ""
    os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""
    os.environ["SUPABASE_DB_URL"] = ""

os.environ["NOVA_STUDY_PASSWORD"] = ""

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


@pytest.fixture(autouse=True)
def reset_ai_runtime_state():
    """Reset in-memory circuit breakers and rate limiters before every test."""
    from nova_study.ai.usage_tracker import circuit_breaker, rate_limiter

    circuit_breaker.reset()
    rate_limiter.reset()
    yield
    circuit_breaker.reset()
    rate_limiter.reset()
