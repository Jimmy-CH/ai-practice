import asyncio
from dataclasses import asdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.analyst import Analyst
from app.agents.base import AgentOutputError
from app.agents.planner import Planner
from app.agents.researcher import Researcher
from app.agents.reviewer import Reviewer
from app.agents.writer import Writer
from app.config import settings
from app.models import Document, Evidence, Run, Step, SubQuestion
from app.models.content import utcnow
from app.orchestrator.events import EventBus
from app.orchestrator.state import (
    TERMINAL_STATUSES,
    RunStatus,
    ensure_transition,
)
from app.retrieval.base import Retriever
from app.services.llm import LLMClient


class Runner:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        bus: EventBus,
        retriever: Retriever,
        llm: LLMClient,
    ):
        self._session_factory = session_factory
        self._bus = bus
        self._retriever = retriever
        self._planner = Planner(llm)
        self._researcher = Researcher(retriever, settings.RESEARCH_TOP_K)
        self._analyst = Analyst(llm)
        self._writer = Writer(llm)
        self._reviewer = Reviewer(llm)
        self._tasks: dict[str, asyncio.Task] = {}

    # ---------- 任务生命周期 ----------

    def is_busy(self) -> bool:
        return any(not task.done() for task in self._tasks.values())

    def start_planning(self, run_id: str) -> None:
        self._spawn(run_id, self._planning(run_id))

    def start_pipeline(self, run_id: str) -> None:
        self._spawn(run_id, self._pipeline(run_id))

    def cancel(self, run_id: str) -> bool:
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def cancel_idle(self, run_id: str) -> None:
        await self._set_status(run_id, RunStatus.CANCELLED)
        await self._bus.publish(run_id, "done", {"status": "cancelled"})

    def _spawn(self, run_id: str, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks[run_id] = task

        def _cleanup(done: asyncio.Task) -> None:
            if self._tasks.get(run_id) is done:
                self._tasks.pop(run_id, None)

        task.add_done_callback(_cleanup)

    # ---------- 阶段 ----------

    async def _planning(self, run_id: str) -> None:
        try:
            await self._set_status(run_id, RunStatus.PLANNING)
            step_id = await self._start_step(run_id, "planner")
            async with self._session_factory() as session:
                run = await session.get(Run, run_id)
                if run is None:
                    return
                topic = run.topic
                rows = (await session.execute(select(Document.filename, Document.chunk_count))).all()
            library = [{"filename": name, "chunks": count} for name, count in rows]
            result = await self._planner.plan(topic, library)
            async with self._session_factory() as session:
                for position, text in enumerate(result.sub_questions):
                    session.add(SubQuestion(run_id=run_id, position=position, text=text, origin="auto"))
                await session.commit()
            await self._finish_step(run_id, step_id, "succeeded", detail=f"生成 {len(result.sub_questions)} 个子问题")
            await self._set_status(run_id, RunStatus.AWAITING_OUTLINE)
        except asyncio.CancelledError:
            await asyncio.shield(self._mark_cancelled(run_id))
            raise
        except Exception as exc:
            await asyncio.shield(self._mark_failed(run_id, exc))

    async def _pipeline(self, run_id: str) -> None:
        try:
            async with self._session_factory() as session:
                run = await session.get(Run, run_id)
                if run is None:
                    return
                topic = run.topic
                questions = (
                    await session.execute(
                        select(SubQuestion)
                        .where(SubQuestion.run_id == run_id)
                        .order_by(SubQuestion.position)
                    )
                ).scalars().all()
                question_rows = [(q.id, q.text) for q in questions]
            if not question_rows:
                raise AgentOutputError("没有可执行的子问题")

            await self._set_status(run_id, RunStatus.RESEARCHING)
            evidence_payload: list[dict] = []
            rank = 0
            for question_id, question_text in question_rows:
                step_id = await self._start_step(run_id, "researcher")
                hits = await self._researcher.research(question_text)
                first_rank = rank + 1
                async with self._session_factory() as session:
                    for hit in hits:
                        rank += 1
                        session.add(
                            Evidence(
                                run_id=run_id,
                                sub_question_id=question_id,
                                chunk_id=hit.chunk_id,
                                filename=hit.filename,
                                page=hit.page,
                                rank=rank,
                                score=hit.score,
                                snippet=hit.snippet,
                            )
                        )
                        evidence_payload.append(
                            {
                                "rank": rank,
                                "filename": hit.filename,
                                "page": hit.page,
                                "snippet": hit.snippet,
                                "sub_question_id": question_id,
                            }
                        )
                    await session.commit()
                detail = f"命中 {len(hits)} 条证据"
                if hits:
                    detail += f"（编号 {first_rank}-{rank}）"
                await self._finish_step(run_id, step_id, "succeeded", detail=detail)

            await self._set_status(run_id, RunStatus.ANALYZING)
            all_points: list[dict] = []
            for question_id, question_text in question_rows:
                step_id = await self._start_step(run_id, "analyst")
                scoped = [item for item in evidence_payload if item["sub_question_id"] == question_id]
                result = await self._analyst.analyze(question_text, scoped)
                all_points.append(
                    {
                        "question": question_text,
                        "points": [{"text": p.text, "evidence": p.evidence} for p in result.points],
                    }
                )
                detail = f"提炼 {len(result.points)} 条要点"
                if result.out_of_range:
                    detail += f"；越界编号 {result.out_of_range}"
                await self._finish_step(run_id, step_id, "succeeded", detail=detail)

            await self._set_status(run_id, RunStatus.WRITING)
            step_id = await self._start_step(run_id, "writer")
            report = await self._writer.write(topic, all_points, evidence_payload)
            async with self._session_factory() as session:
                run = await session.get(Run, run_id)
                run.report_markdown = report
                await session.commit()
            await self._finish_step(run_id, step_id, "succeeded", detail=f"报告 {len(report)} 字符")

            await self._set_status(run_id, RunStatus.REVIEWING)
            step_id = await self._start_step(run_id, "reviewer")
            review = await self._reviewer.review(report, evidence_payload)
            async with self._session_factory() as session:
                run = await session.get(Run, run_id)
                run.review_issues = [asdict(issue) for issue in review.issues]
                await session.commit()
            await self._finish_step(
                run_id, step_id, "succeeded", detail=f"发现 {len(review.issues)} 个问题：{review.summary}"
            )

            await self._set_status(run_id, RunStatus.DONE)
            await self._bus.publish(run_id, "done", {"status": "done"})
        except asyncio.CancelledError:
            await asyncio.shield(self._mark_cancelled(run_id))
            raise
        except Exception as exc:
            await asyncio.shield(self._mark_failed(run_id, exc))

    # ---------- 状态与步骤 ----------

    async def _set_status(self, run_id: str, target: RunStatus, **fields) -> None:
        async with self._session_factory() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return
            ensure_transition(RunStatus(run.status), target)
            run.status = target.value
            for key, value in fields.items():
                setattr(run, key, value)
            if target in TERMINAL_STATUSES:
                run.finished_at = utcnow()
            await session.commit()
        await self._bus.publish(
            run_id, "run", {"status": target.value, "error_code": fields.get("error_code")}
        )

    async def _start_step(self, run_id: str, agent: str) -> str:
        async with self._session_factory() as session:
            position = (
                await session.execute(select(func.count(Step.id)).where(Step.run_id == run_id))
            ).scalar_one()
            step = Step(run_id=run_id, agent=agent, position=position, status="running")
            session.add(step)
            await session.commit()
            payload = {
                "id": step.id,
                "agent": step.agent,
                "position": step.position,
                "status": step.status,
                "detail": None,
                "started_at": step.started_at.isoformat(),
                "finished_at": None,
            }
        await self._bus.publish(run_id, "step", payload)
        return payload["id"]

    async def _finish_step(
        self, run_id: str, step_id: str, status: str, detail: str | None = None, error: str | None = None
    ) -> None:
        async with self._session_factory() as session:
            step = await session.get(Step, step_id)
            step.status = status
            step.detail = detail
            step.error = error
            step.finished_at = utcnow()
            await session.commit()
            payload = {
                "id": step.id,
                "agent": step.agent,
                "position": step.position,
                "status": step.status,
                "detail": step.detail,
                "started_at": step.started_at.isoformat(),
                "finished_at": step.finished_at.isoformat(),
            }
        await self._bus.publish(run_id, "step", payload)

    async def _mark_cancelled(self, run_id: str) -> None:
        async with self._session_factory() as session:
            run = await session.get(Run, run_id)
            if run is None or RunStatus(run.status) in TERMINAL_STATUSES:
                return
            running = (
                await session.execute(
                    select(Step).where(Step.run_id == run_id, Step.status == "running")
                )
            ).scalars().all()
            for step in running:
                step.status = "skipped"
                step.finished_at = utcnow()
            run.status = RunStatus.CANCELLED.value
            run.finished_at = utcnow()
            await session.commit()
        await self._bus.publish(run_id, "run", {"status": "cancelled", "error_code": None})
        await self._bus.publish(run_id, "done", {"status": "cancelled"})

    async def _mark_failed(self, run_id: str, exc: Exception) -> None:
        code = getattr(exc, "code", None)
        if code is None:
            code = "llm_bad_json" if isinstance(exc, AgentOutputError) else "internal"
        message = str(exc)[:500]
        async with self._session_factory() as session:
            run = await session.get(Run, run_id)
            if run is None or RunStatus(run.status) in TERMINAL_STATUSES:
                return
            running = (
                await session.execute(
                    select(Step).where(Step.run_id == run_id, Step.status == "running")
                )
            ).scalars().all()
            for step in running:
                step.status = "failed"
                step.error = message
                step.finished_at = utcnow()
            run.status = RunStatus.FAILED.value
            run.error_code = code
            run.error_message = message
            run.finished_at = utcnow()
            await session.commit()
        await self._bus.publish(run_id, "run", {"status": "failed", "error_code": code})
        await self._bus.publish(run_id, "error", {"code": code, "message": message})
        await self._bus.publish(run_id, "done", {"status": "failed"})
