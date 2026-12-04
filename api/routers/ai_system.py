"""Multi-provider AI routing, live discovery, benchmark summary, and usage telemetry endpoints."""

from fastapi import APIRouter

from nova_study.ai.model_registry import load_benchmark_summary
from nova_study.ai.model_router import model_router
from nova_study.ai.usage_tracker import get_usage_summary

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status")
async def get_ai_routing_status():
    """Return provider availability, task routing chains, registered models, and circuit-breaker state."""
    return model_router.get_routing_status()


@router.get("/usage")
async def get_ai_usage(limit: int = 25):
    """Return aggregated and recent AI usage telemetry across providers and tasks."""
    return await get_usage_summary(limit_recent=limit)


@router.get("/benchmarks")
async def get_ai_benchmarks():
    """Return empirical Nova Study benchmark scores and model selection rationale."""
    return load_benchmark_summary()


@router.get("/discover")
async def discover_provider_models():
    """Probe live authenticated model listings across configured providers (never exposes API keys)."""
    return await model_router.discover_live_models()
