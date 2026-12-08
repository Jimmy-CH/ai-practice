from app.config import settings
from app.database import dispose_engine, get_engine


def test_settings_defaults():
    assert settings.CHUNK_SIZE == 800
    assert settings.CHUNK_OVERLAP == 100
    assert settings.RESEARCH_TOP_K == 5
    assert settings.MAX_UPLOAD_MB == 20
    assert settings.DEEPSEEK_MODEL == "deepseek-chat"


def test_database_url_is_async_sqlite():
    assert settings.DATABASE_URL.startswith("sqlite+aiosqlite:///")
    assert settings.DATABASE_URL.endswith("app.db")


async def test_get_engine_creates_missing_data_dir(tmp_path, monkeypatch):
    """data/ 被 .gitignore 忽略，全新检出时必须自动创建，否则连库报 unable to open database file。"""
    target = tmp_path / "data" / "app.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{target.as_posix()}")
    try:
        get_engine()
        assert target.parent.is_dir()
    finally:
        await dispose_engine()
