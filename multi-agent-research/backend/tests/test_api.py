import pytest
from sqlalchemy import select

from app.models import Chunk, Document, Run


def _pdf_bytes():
    from pathlib import Path

    return (Path(__file__).parent / "fixtures" / "sample.pdf").read_bytes()


async def _upload(client, filename="guide.txt", content="RAG 是一种检索增强生成方案，把检索与大模型生成结合起来。".encode("utf-8")):
    return await client.post("/api/documents", files={"file": (filename, content)})


async def _wait_status(client, run_id, expected, tries=200):
    import asyncio

    for _ in range(tries):
        response = await client.get(f"/api/runs/{run_id}")
        if response.json()["status"] == expected:
            return response.json()
        await asyncio.sleep(0.02)
    raise AssertionError(f"run did not reach {expected}")


async def test_upload_and_list_documents(client):
    response = await _upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "guide.txt" and body["chunk_count"] >= 1

    listing = await client.get("/api/documents")
    assert listing.status_code == 200 and len(listing.json()) == 1


async def test_upload_pdf_keeps_page(client):
    response = await _upload(client, "sample.pdf", _pdf_bytes())
    assert response.status_code == 201
    assert response.json()["chunk_count"] >= 1


async def test_upload_rejects_unsupported_extension(client):
    response = await _upload(client, "a.docx", b"x")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "unsupported_file"


async def test_upload_rejects_empty_text(client):
    response = await _upload(client, "blank.txt", b"   \n")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "empty_document"


async def test_delete_document(client):
    created = (await _upload(client)).json()
    response = await client.delete(f"/api/documents/{created['id']}")
    assert response.status_code == 204
    assert (await client.get("/api/documents")).json() == []
    assert (await client.delete(f"/api/documents/{created['id']}")).status_code == 404


async def test_create_run_requires_library(client):
    response = await client.post("/api/runs", json={"topic": "RAG 调研"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "empty_library"


async def test_create_run_requires_topic(client):
    await _upload(client)
    response = await client.post("/api/runs", json={"topic": "   "})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "empty_topic"


async def test_create_run_and_reach_outline(client):
    await _upload(client)
    created = await client.post("/api/runs", json={"topic": "RAG 调研"})
    assert created.status_code == 201
    run_id = created.json()["id"]

    detail = await _wait_status(client, run_id, "awaiting_outline")
    assert [q["text"] for q in detail["sub_questions"]] == ["什么是 RAG", "BM25 如何工作"]
    assert detail["steps"][0]["agent"] == "planner"


async def test_update_outline_and_resume_to_done(client, session_factory):
    await _upload(client)
    run_id = (await client.post("/api/runs", json={"topic": "RAG 调研"})).json()["id"]
    await _wait_status(client, run_id, "awaiting_outline")

    updated = await client.put(f"/api/runs/{run_id}/outline", json={"sub_questions": ["什么是 RAG"]})
    assert updated.status_code == 200
    assert [q["text"] for q in updated.json()] == ["什么是 RAG"]

    resumed = await client.post(f"/api/runs/{run_id}/resume")
    assert resumed.status_code == 202
    detail = await _wait_status(client, run_id, "done")
    assert detail["report_markdown"].startswith("# 调研报告")
    assert detail["review_issues"] == []
    assert detail["evidence"][0]["rank"] == 1

    report = await client.get(f"/api/runs/{run_id}/report.md")
    assert report.status_code == 200
    assert report.text.startswith("# 调研报告")


async def test_resume_rejected_before_outline(client):
    await _upload(client)
    run_id = (await client.post("/api/runs", json={"topic": "RAG 调研"})).json()["id"]
    response = await client.post(f"/api/runs/{run_id}/resume")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_state"


async def test_invalid_outline_rejected(client):
    await _upload(client)
    run_id = (await client.post("/api/runs", json={"topic": "RAG 调研"})).json()["id"]
    await _wait_status(client, run_id, "awaiting_outline")
    response = await client.put(f"/api/runs/{run_id}/outline", json={"sub_questions": ["  ", ""]})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_outline"


async def test_busy_when_another_run_is_active(slow_client):
    await _upload(slow_client)
    first = await slow_client.post("/api/runs", json={"topic": "RAG 调研"})
    assert first.status_code == 201
    second = await slow_client.post("/api/runs", json={"topic": "第二个主题"})
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "busy"
    await _wait_status(slow_client, first.json()["id"], "awaiting_outline")


async def test_cancel_awaiting_outline(client):
    await _upload(client)
    run_id = (await client.post("/api/runs", json={"topic": "RAG 调研"})).json()["id"]
    await _wait_status(client, run_id, "awaiting_outline")
    response = await client.post(f"/api/runs/{run_id}/cancel")
    assert response.status_code == 202
    detail = await _wait_status(client, run_id, "cancelled")
    assert detail["status"] == "cancelled"


async def test_delete_run_rejects_active(slow_client):
    await _upload(slow_client)
    run_id = (await slow_client.post("/api/runs", json={"topic": "RAG 调研"})).json()["id"]
    await _wait_status(slow_client, run_id, "planning")
    response = await slow_client.delete(f"/api/runs/{run_id}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_state"
    await _wait_status(slow_client, run_id, "awaiting_outline")
    assert (await slow_client.delete(f"/api/runs/{run_id}")).status_code == 204


async def test_missing_run_returns_404(client):
    response = await client.get("/api/runs/not-exist")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "run_not_found"


async def test_restart_marks_only_running_runs_interrupted(session_factory):
    from app.main import _mark_interrupted

    async with session_factory() as session:
        session.add(Run(topic="执行中", status="researching"))
        session.add(Run(topic="待确认", status="awaiting_outline"))
        await session.commit()

    await _mark_interrupted()

    async with session_factory() as session:
        runs = {row.topic: row for row in (await session.execute(select(Run))).scalars().all()}
    assert runs["执行中"].status == "failed"
    assert runs["执行中"].error_code == "interrupted"
    assert runs["待确认"].status == "awaiting_outline"
