from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import select

from app.api.router import router
from app.database import Base, dispose_engine, get_engine, get_sessionmaker
from app.models import Run
from app.orchestrator.events import EventBus
from app.orchestrator.runner import Runner
from app.orchestrator.state import TERMINAL_STATUSES, RunStatus
from app.retrieval.bm25 import SqlBM25Retriever
from app.services.llm import LLMClient, get_llm, llm_configured


async def _create_tables() -> None:
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _mark_interrupted() -> None:
    """重启时把“进程内执行中”的 run 置 failed；awaiting_outline 不占执行位，保持可恢复。"""
    session_factory = get_sessionmaker()
    async with session_factory() as session:
        runs = (await session.execute(select(Run))).scalars().all()
        for run in runs:
            status = RunStatus(run.status)
            if status == RunStatus.AWAITING_OUTLINE or status in TERMINAL_STATUSES:
                continue
            run.status = RunStatus.FAILED.value
            run.error_code = "interrupted"
            run.error_message = "服务重启中断"
        await session.commit()


def create_app(llm: LLMClient | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await _create_tables()
        await _mark_interrupted()
        session_factory = get_sessionmaker()
        app.state.session_factory = session_factory
        app.state.bus = EventBus()
        app.state.llm = llm or get_llm()
        app.state.llm_ready = llm is not None or llm_configured()
        app.state.runner = Runner(
            session_factory=session_factory,
            bus=app.state.bus,
            retriever=SqlBM25Retriever(session_factory),
            llm=app.state.llm,
        )
        yield
        await dispose_engine()

    app = FastAPI(title="multi-agent-research", lifespan=lifespan)
    app.include_router(router)
    return app


app = create_app()
