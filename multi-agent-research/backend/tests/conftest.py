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
