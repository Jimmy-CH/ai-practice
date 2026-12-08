import asyncio
import json

import pytest

from app.api.events import event_stream
from app.models import Run
from app.orchestrator.events import EventBus


class FakeRequest:
    """替代 Starlette Request，只提供 event_stream 需要的方法。"""

    async def is_disconnected(self) -> bool:
        return False


async def _upload(client, filename="guide.txt", content="RAG 是一种检索增强生成方案，把检索与大模型生成结合起来。".encode("utf-8")):
    return await client.post("/api/documents", files={"file": (filename, content)})


async def _wait_status(client, run_id, expected, tries=200):
    for _ in range(tries):
        response = await client.get(f"/api/runs/{run_id}")
        if response.json()["status"] == expected:
            return response.json()
        await asyncio.sleep(0.02)
    raise AssertionError(f"run did not reach {expected}")


async def _create_cancelled_run(client) -> str:
    await _upload(client)
    run_id = (await client.post("/api/runs", json={"topic": "RAG 调研"})).json()["id"]
    await _wait_status(client, run_id, "awaiting_outline")
    await client.post(f"/api/runs/{run_id}/cancel")
    await _wait_status(client, run_id, "cancelled")
    return run_id


async def _new_run(session_factory, status: str) -> str:
    async with session_factory() as session:
        run = Run(topic="RAG 调研", status=status)
        session.add(run)
        await session.commit()
        return run.id


def _snapshot_data(text: str) -> dict:
    return json.loads(text.split("data: ", 1)[1].split("\n\n", 1)[0])


async def test_events_unknown_run_returns_404(client):
    response = await client.get("/api/runs/not-exist/events")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "run_not_found"


async def test_terminal_run_streams_only_snapshot(client):
    run_id = await _create_cancelled_run(client)
    response = await client.get(f"/api/runs/{run_id}/events")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.count("event: ") == 1
    assert response.text.startswith("event: snapshot")


async def test_snapshot_carries_run_detail(client):
    run_id = await _create_cancelled_run(client)
    response = await client.get(f"/api/runs/{run_id}/events")
    payload = _snapshot_data(response.text)
    assert payload["status"] == "cancelled"
    assert [item["text"] for item in payload["sub_questions"]] == ["什么是 RAG", "BM25 如何工作"]
    assert payload["steps"][0]["agent"] == "planner"
    assert payload["review_issues"] is None


async def test_event_stream_forwards_bus_events(session_factory):
    run_id = await _new_run(session_factory, "researching")
    bus = EventBus()
    stream = event_stream(run_id, session_factory, bus, FakeRequest())

    assert (await stream.__anext__()).startswith("event: snapshot")

    await bus.publish(run_id, "step", {"id": "s1", "agent": "researcher", "position": 1})
    step_chunk = await stream.__anext__()
    assert step_chunk.startswith("event: step")
    assert json.loads(step_chunk.split("data: ", 1)[1].strip()) == {
        "id": "s1",
        "agent": "researcher",
        "position": 1,
    }

    await bus.publish(run_id, "done", {"status": "done"})
    assert (await stream.__anext__()).startswith("event: done")
    with pytest.raises(StopAsyncIteration):
        await stream.__anext__()


async def test_event_stream_sends_heartbeat(session_factory, monkeypatch):
    monkeypatch.setattr("app.api.events.HEARTBEAT_SECONDS", 0.01)
    run_id = await _new_run(session_factory, "researching")
    stream = event_stream(run_id, session_factory, EventBus(), FakeRequest())

    assert (await stream.__anext__()).startswith("event: snapshot")
    assert await stream.__anext__() == ": ping\n\n"
    await stream.aclose()


async def test_event_stream_unsubscribes_on_close(session_factory):
    run_id = await _new_run(session_factory, "planning")
    bus = EventBus()
    stream = event_stream(run_id, session_factory, bus, FakeRequest())

    await stream.__anext__()
    assert bus.subscriber_count(run_id) == 1
    await stream.aclose()
    assert bus.subscriber_count(run_id) == 0
