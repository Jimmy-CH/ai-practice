import asyncio

from sqlalchemy import select

from app.models import Chunk, Document, Evidence, Run, Step, SubQuestion
from app.orchestrator.events import EventBus
from app.orchestrator.runner import Runner
from app.retrieval.base import EvidenceHit
from app.services.llm import FakeLLM

RESPONSES = {
    "ROLE=planner": '{"sub_questions": ["什么是 RAG", "BM25 如何工作"], "rationale": "先定义再方法"}',
    "ROLE=analyst": '{"points": [{"text": "RAG 结合检索与生成", "evidence": [1]}]}',
    "ROLE=writer": "# 调研报告\n\nRAG 结合检索与生成 [1]。",
    "ROLE=reviewer": '{"issues": [], "summary": "未发现问题"}',
}


class StaticRetriever:
    def __init__(self, hits_by_question: dict[str, list[EvidenceHit]]):
        self.hits_by_question = hits_by_question

    async def search(self, question: str, top_k: int) -> list[EvidenceHit]:
        return self.hits_by_question.get(question, [])[:top_k]


def _hit(chunk_id: str, score: float = 1.0) -> EvidenceHit:
    return EvidenceHit(chunk_id=chunk_id, document_id="d", filename="guide.txt", page=1, score=score, snippet="snippet")


def _runner(session_factory, llm=None, retriever=None) -> Runner:
    return Runner(
        session_factory=session_factory,
        bus=EventBus(),
        retriever=retriever or StaticRetriever({}),
        llm=llm or FakeLLM(RESPONSES),
    )


async def _wait_idle(runner: Runner, timeout: float = 5.0) -> None:
    """按截止时间等待，而不是固定轮询次数：Windows 下 sleep(0.01) 可能提前返回，
    固定次数会在 1 秒内耗尽，使慢机器上的完整流水线误判超时。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while runner.is_busy():
        if loop.time() > deadline:
            raise AssertionError("orchestrator did not finish in time")
        await asyncio.sleep(0.01)


async def _create_run(session_factory, topic: str = "RAG 调研") -> str:
    async with session_factory() as session:
        run = Run(topic=topic, status="pending")
        session.add(run)
        await session.commit()
        return run.id


async def test_planning_stops_at_awaiting_outline(session_factory):
    run_id = await _create_run(session_factory)
    runner = _runner(session_factory)
    runner.start_planning(run_id)
    await _wait_idle(runner)

    async with session_factory() as session:
        run = await session.get(Run, run_id)
        questions = (await session.execute(select(SubQuestion).order_by(SubQuestion.position))).scalars().all()
        steps = (await session.execute(select(Step).order_by(Step.position))).scalars().all()
    assert run.status == "awaiting_outline"
    assert [q.text for q in questions] == ["什么是 RAG", "BM25 如何工作"]
    assert len(steps) == 1 and steps[0].agent == "planner" and steps[0].status == "succeeded"


async def test_pipeline_produces_report_and_ranked_evidence(session_factory):
    async with session_factory() as session:
        document = Document(filename="guide.txt", ext="txt", size_bytes=1, char_count=1, chunk_count=2)
        session.add(document)
        await session.flush()
        session.add(Chunk(document_id=document.id, position=0, page=None, start=0, end=5, text="检索增强生成"))
        session.add(Chunk(document_id=document.id, position=1, page=None, start=5, end=10, text="BM25 打分"))
        await session.commit()
        chunk_ids = [row.id for row in (await session.execute(select(Chunk).order_by(Chunk.position))).scalars().all()]

    run_id = await _create_run(session_factory)
    retriever = StaticRetriever(
        {
            "什么是 RAG": [_hit(chunk_ids[0], 1.9), _hit(chunk_ids[1], 1.2)],
            "BM25 如何工作": [_hit(chunk_ids[1], 2.5)],
        }
    )
    runner = _runner(session_factory, retriever=retriever)
    runner.start_planning(run_id)
    await _wait_idle(runner)
    runner.start_pipeline(run_id)
    await _wait_idle(runner)

    async with session_factory() as session:
        run = await session.get(Run, run_id)
        evidence = (await session.execute(select(Evidence).order_by(Evidence.rank))).scalars().all()
        steps = (await session.execute(select(Step).order_by(Step.position))).scalars().all()
    assert run.status == "done"
    assert [item.rank for item in evidence] == [1, 2, 3]
    assert evidence[2].filename == "guide.txt"
    assert run.report_markdown.startswith("# 调研报告")
    assert run.review_issues == []
    assert [step.agent for step in steps] == [
        "planner", "researcher", "researcher", "analyst", "analyst", "writer", "reviewer",
    ]


async def test_cancel_marks_running_step_skipped(session_factory):
    run_id = await _create_run(session_factory)
    slow = FakeLLM(RESPONSES, delay=0.3)
    runner = _runner(session_factory, llm=slow)
    runner.start_planning(run_id)
    await asyncio.sleep(0.05)
    assert runner.cancel(run_id) is True
    await _wait_idle(runner)

    async with session_factory() as session:
        run = await session.get(Run, run_id)
        steps = (await session.execute(select(Step))).scalars().all()
    assert run.status == "cancelled"
    assert steps[0].status == "skipped"


async def test_bad_json_marks_run_failed(session_factory):
    run_id = await _create_run(session_factory)
    runner = _runner(session_factory, llm=FakeLLM({"ROLE=planner": "not json"}))
    runner.start_planning(run_id)
    await _wait_idle(runner)

    async with session_factory() as session:
        run = await session.get(Run, run_id)
    assert run.status == "failed"
    assert run.error_code == "llm_bad_json"


async def test_failure_publishes_error_event(session_factory):
    run_id = await _create_run(session_factory)
    bus = EventBus()
    queue = bus.subscribe(run_id)
    runner = Runner(
        session_factory=session_factory,
        bus=bus,
        retriever=StaticRetriever({}),
        llm=FakeLLM({"ROLE=planner": "not json"}),
    )
    runner.start_planning(run_id)
    await _wait_idle(runner)

    names = []
    while not queue.empty():
        names.append(queue.get_nowait().name)
    assert names[-2:] == ["error", "done"]
