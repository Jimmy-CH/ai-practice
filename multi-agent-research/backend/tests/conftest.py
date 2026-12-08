import os
from unittest.mock import patch

import pytest_asyncio
from pydantic_settings.sources import DotEnvSettingsSource

_ENV_KEYS = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "CHUNK_SIZE",
    "CHUNK_OVERLAP",
    "RESEARCH_TOP_K",
    "MAX_UPLOAD_MB",
    "LLM_TIMEOUT",
    "DATABASE_URL",
)

_saved_env = {key: os.environ.pop(key) for key in _ENV_KEYS if key in os.environ}
try:
    # 屏蔽 dotenv 读取，使生产单例以纯默认值构造，不受本地 .env 影响
    with patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}):
        import app.config  # noqa: F401
        import app.database  # noqa: F401
finally:
    os.environ.update(_saved_env)

from app import database  # noqa: E402
from app.config import settings  # noqa: E402


@pytest_asyncio.fixture
async def session_factory(tmp_path, monkeypatch):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    await database.dispose_engine()
    async with database.get_engine().begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    yield database.get_sessionmaker()
    await database.dispose_engine()


@pytest_asyncio.fixture
async def db_session(session_factory):
    async with session_factory() as session:
        yield session


from contextlib import asynccontextmanager  # noqa: E402

import httpx  # noqa: E402

from app.main import create_app  # noqa: E402
from app.services.llm import FakeLLM  # noqa: E402

DEFAULT_RESPONSES = {
    "ROLE=planner": '{"sub_questions": ["什么是 RAG", "BM25 如何工作"], "rationale": "先定义再方法"}',
    "ROLE=analyst": '{"points": [{"text": "RAG 结合检索与生成", "evidence": [1]}]}',
    "ROLE=writer": "# 调研报告\n\nRAG 结合检索与生成 [1]。",
    "ROLE=reviewer": '{"issues": [], "summary": "未发现问题"}',
}


def _make_app(delay: float = 0.0):
    return create_app(llm=FakeLLM(DEFAULT_RESPONSES, delay=delay))


@asynccontextmanager
async def _make_client(app):
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


@pytest_asyncio.fixture
async def client(session_factory):
    """默认 client：FakeLLM 无延迟，用于终态断言与 CRUD。"""
    async with _make_client(_make_app()) as http:
        yield http


@pytest_asyncio.fixture
async def slow_client(session_factory):
    """慢速 client：用于「执行中」守卫断言。"""
    async with _make_client(_make_app(delay=0.2)) as http:
        yield http
