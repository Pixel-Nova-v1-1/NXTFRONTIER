"""Real-time user-scoped operation progress tracker with SSE pub/sub."""

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Any, AsyncIterator, Literal, Optional

ProgressMode = Literal["determinate", "stage_estimated", "indeterminate"]
LifecycleState = Literal[
    "idle",
    "preparing",
    "processing",
    "finalizing",
    "completed",
    "failed",
    "cancelled",
]


@dataclass
class ProgressEvent:
    """Single progress snapshot emitted by a backend operation."""

    operation_id: str
    user_id: str
    operation_type: str
    lifecycle: LifecycleState
    mode: ProgressMode
    percent: Optional[int]  # 0..100 or None when indeterminate
    stage: str
    stage_label: str
    description: Optional[str] = None
    stage_min: int = 0
    stage_max: int = 100
    error: Optional[str] = None
    result_id: Optional[str] = None
    timestamp: float = field(default_factory=time.time)

    def to_public_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("user_id", None)
        return d


class ProgressBroker:
    """In-memory user-scoped progress store and SSE fan-out broker."""

    def __init__(self, ttl_seconds: int = 1800) -> None:
        self._events: dict[str, ProgressEvent] = {}
        self._subscribers: dict[str, list[asyncio.Queue[ProgressEvent]]] = {}
        self._cancelled: set[str] = set()
        self._ttl = ttl_seconds

    def _prune(self) -> None:
        now = time.time()
        expired = [
            op_id
            for op_id, ev in self._events.items()
            if (now - ev.timestamp) > self._ttl
            and ev.lifecycle in ("completed", "failed", "cancelled")
        ]
        for op_id in expired:
            self._events.pop(op_id, None)
            self._subscribers.pop(op_id, None)
            self._cancelled.discard(op_id)

    def emit(
        self,
        operation_id: Optional[str],
        *,
        user_id: str,
        operation_type: str,
        lifecycle: LifecycleState,
        mode: ProgressMode,
        percent: Optional[float],
        stage: str,
        stage_label: str,
        description: Optional[str] = None,
        stage_min: Optional[float] = None,
        stage_max: Optional[float] = None,
        error: Optional[str] = None,
        result_id: Optional[str] = None,
    ) -> Optional[ProgressEvent]:
        if not operation_id:
            return None

        self._prune()

        # Never emit 100% unless genuinely completed
        prev = self._events.get(operation_id)
        safe_percent: Optional[int] = None
        if percent is not None:
            safe_percent = max(0, min(100, int(round(percent))))
        elif mode != "indeterminate":
            safe_percent = prev.percent if (prev and prev.percent is not None) else 0
        if safe_percent is not None and lifecycle != "completed" and safe_percent >= 100:
            safe_percent = 99

        safe_stage_min = max(0, min(100, int(round(stage_min)))) if stage_min is not None else 0
        safe_stage_max = max(0, min(100, int(round(stage_max)))) if stage_max is not None else 100

        ev = ProgressEvent(
            operation_id=operation_id,
            user_id=user_id,
            operation_type=operation_type,
            lifecycle=lifecycle,
            mode=mode,
            percent=safe_percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
            stage_min=safe_stage_min,
            stage_max=safe_stage_max,
            error=error,
            result_id=result_id,
        )
        self._events[operation_id] = ev

        for q in list(self._subscribers.get(operation_id, [])):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass
        return ev

    def cancel(self, operation_id: str, *, user_id: str) -> Optional[ProgressEvent]:
        ev = self._events.get(operation_id)
        if ev and ev.user_id != user_id:
            return None
        self._cancelled.add(operation_id)
        return self.emit(
            operation_id,
            user_id=user_id,
            operation_type=ev.operation_type if ev else "operation",
            lifecycle="cancelled",
            mode="indeterminate",
            percent=ev.percent if ev else None,
            stage="cancelled",
            stage_label="Operation cancelled",
            description="Cancelled by user.",
        )

    def is_cancelled(self, operation_id: Optional[str]) -> bool:
        return bool(operation_id and operation_id in self._cancelled)

    def get_latest(self, operation_id: str, *, user_id: str) -> Optional[ProgressEvent]:
        ev = self._events.get(operation_id)
        if not ev or ev.user_id != user_id:
            return None
        return ev

    async def subscribe(
        self,
        operation_id: str,
        *,
        user_id: str,
        timeout_seconds: float = 300.0,
    ) -> AsyncIterator[ProgressEvent]:
        """Yield live ProgressEvents for an operation owned by user_id."""
        queue: asyncio.Queue[ProgressEvent] = asyncio.Queue(maxsize=64)
        self._subscribers.setdefault(operation_id, []).append(queue)
        try:
            existing = self.get_latest(operation_id, user_id=user_id)
            if existing is not None:
                yield existing
                if existing.lifecycle in ("completed", "failed", "cancelled"):
                    return

            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                remaining = max(0.5, min(15.0, deadline - time.monotonic()))
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=remaining)
                except asyncio.TimeoutError:
                    # Re-check if event arrived and completed
                    cur = self.get_latest(operation_id, user_id=user_id)
                    if cur and cur.lifecycle in ("completed", "failed", "cancelled"):
                        yield cur
                        return
                    continue
                if ev.user_id != user_id:
                    continue
                yield ev
                if ev.lifecycle in ("completed", "failed", "cancelled"):
                    return
        finally:
            subs = self._subscribers.get(operation_id)
            if subs and queue in subs:
                subs.remove(queue)
                if not subs:
                    self._subscribers.pop(operation_id, None)


progress_broker = ProgressBroker()
