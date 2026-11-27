import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Chunk, Document, Evidence, Run, Step, SubQuestion


async def _seed_document(session):
    doc = Document(filename="a.txt", ext="txt", size_bytes=10, char_count=10, chunk_count=1)
    session.add(doc)
    await session.flush()
    session.add(Chunk(document_id=doc.id, position=0, page=None, start=0, end=10, text="hello world"))
    await session.commit()
    return doc


async def test_document_chunks_roundtrip(db_session):
    doc = await _seed_document(db_session)
    chunks = (await db_session.execute(select(Chunk).where(Chunk.document_id == doc.id))).scalars().all()
    assert len(chunks) == 1
    assert chunks[0].text == "hello world"


async def test_delete_document_cascades_chunks(db_session):
    doc = await _seed_document(db_session)
    await db_session.delete(doc)
    await db_session.commit()
    chunks = (await db_session.execute(select(Chunk))).scalars().all()
    assert chunks == []


async def test_chunk_position_unique(db_session):
    doc = await _seed_document(db_session)
    db_session.add(Chunk(document_id=doc.id, position=0, page=None, start=0, end=1, text="dup"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_run_relations_and_evidence_snapshot(db_session):
    doc = await _seed_document(db_session)
    chunk = (await db_session.execute(select(Chunk))).scalar_one()
    run = Run(topic="RAG 趋势", status="done", review_issues=[{"severity": "low"}])
    db_session.add(run)
    await db_session.flush()
    question = SubQuestion(run_id=run.id, position=0, text="什么是 RAG", origin="auto")
    db_session.add(question)
    await db_session.flush()
    db_session.add(Evidence(
        run_id=run.id, sub_question_id=question.id, chunk_id=chunk.id,
        filename="a.txt", page=None, rank=1, score=1.5, snippet="hello",
    ))
    db_session.add(Step(run_id=run.id, agent="planner", position=0, status="succeeded"))
    await db_session.commit()

    await db_session.delete(doc)
    await db_session.commit()

    saved = (await db_session.execute(select(Evidence))).scalar_one()
    assert saved.chunk_id is None
    assert saved.filename == "a.txt"
    assert saved.rank == 1
    assert run.review_issues == [{"severity": "low"}]
