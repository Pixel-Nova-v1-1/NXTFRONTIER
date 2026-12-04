"""Request body size enforcement middleware for Nova Study."""

import os

from loguru import logger
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from nova_study.config import DEFAULT_MAX_UPLOAD_SIZE_MB


def get_max_upload_size_bytes() -> int:
    """Resolve max upload size in bytes from NOVA_STUDY_MAX_UPLOAD_SIZE_MB."""
    raw = os.environ.get("NOVA_STUDY_MAX_UPLOAD_SIZE_MB", "").strip()
    try:
        mb = float(raw) if raw else float(DEFAULT_MAX_UPLOAD_SIZE_MB)
    except ValueError:
        mb = float(DEFAULT_MAX_UPLOAD_SIZE_MB)
    if mb <= 0:
        logger.warning(f"Invalid max upload size '{raw}'; using {DEFAULT_MAX_UPLOAD_SIZE_MB}MB")
        mb = float(DEFAULT_MAX_UPLOAD_SIZE_MB)
    return int(mb * 1024 * 1024)


class _RequestBodyTooLarge(Exception):
    pass


class MaxBodySizeMiddleware:
    """Reject oversized HTTP request bodies with 413 before parsing."""

    def __init__(self, app: ASGIApp, max_body_size: int) -> None:
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_body_size:
                    await _send_413(send)
                    return
            except ValueError:
                pass

        total_size = 0
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        async def receive_wrapper() -> Message:
            nonlocal total_size
            message = await receive()
            if message["type"] == "http.request":
                total_size += len(message.get("body") or b"")
                if total_size > self.max_body_size:
                    raise _RequestBodyTooLarge()
            return message

        try:
            await self.app(scope, receive_wrapper, send_wrapper)
        except _RequestBodyTooLarge:
            if not response_started:
                await _send_413(send)


async def _send_413(send: Send) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send(
        {
            "type": "http.response.body",
            "body": b'{"detail":"Uploaded file exceeds the maximum allowed size"}',
        }
    )
