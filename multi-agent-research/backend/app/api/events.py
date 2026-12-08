import asyncio
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.errors import api_error
from app.api.runs import build_run_detail
from app.database import get_db
from app.models import Run
from app.orchestrator.events import EventBus
from app.orchestrator.state import ACTIVE_STATUSES, RunStatus

router = APIRouter(prefix="/api/runs", tags=["events"])

HEARTBEAT_SECONDS = 15.0


def sse_format(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def event_stream(
    run_id: str,
    session_factory: async_sessionmaker[AsyncSession],
    bus: EventBus,
    request: Request,
):
    """先订阅再取快照，避免快照查询期间的事件丢失；非执行态发完快照即结束。"""
    queue = bus.subscribe(run_id)
    try:
        async with session_factory() as session:
            run = await session.get(Run, run_id)
            if run is None:
                yield sse_format("error", {"code": "run_not_found", "message": "运行不存在"})
                return
            snapshot = (await build_run_detail(session, run)).model_dump(mode="json")
        yield sse_format("snapshot", snapshot)

        if RunStatus(snapshot["status"]) not in ACTIVE_STATUSES:
            return

        while True:
            if await request.is_disconnected():
                return
            try:
                event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            yield sse_format(event.name, event.data)
            if event.name == "done":
                return
    finally:
        bus.unsubscribe(run_id, queue)


@router.get("/{run_id}/events")
async def stream_run_events(
    run_id: str, request: Request, session: AsyncSession = Depends(get_db)
):
    run = await session.get(Run, run_id)
    if run is None:
        raise api_error(404, "run_not_found", "运行不存在")
    return StreamingResponse(
        event_stream(run_id, request.app.state.session_factory, request.app.state.bus, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
