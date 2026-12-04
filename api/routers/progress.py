"""Real-time progress SSE stream, polling fallback, and cancellation router."""

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from nova_study.database.connection import get_active_user_id
from nova_study.exceptions import NotFoundError
from services.progress.tracker import progress_broker

router = APIRouter(prefix="/progress", tags=["progress"])


@router.get("/{operation_id}")
async def get_operation_progress(operation_id: str):
    """Return latest progress snapshot for an operation owned by the authenticated user."""
    uid = get_active_user_id()
    ev = progress_broker.get_latest(operation_id, user_id=uid)
    if not ev:
        raise NotFoundError(f"Operation '{operation_id}' not found")
    return ev.to_public_dict()


@router.post("/{operation_id}/cancel")
async def cancel_operation(operation_id: str):
    """Request cooperative cancellation of a running operation owned by the user."""
    uid = get_active_user_id()
    ev = progress_broker.cancel(operation_id, user_id=uid)
    if not ev:
        raise NotFoundError(f"Operation '{operation_id}' not found")
    return ev.to_public_dict()


@router.get("/{operation_id}/stream")
async def stream_operation_progress(operation_id: str):
    """Stream Server-Sent Events (SSE) for real-time operation progress."""
    uid = get_active_user_id()

    async def event_generator():
        yield ": connected\n\n"
        async for ev in progress_broker.subscribe(operation_id, user_id=uid):
            payload = json.dumps(ev.to_public_dict())
            yield f"event: progress\ndata: {payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
