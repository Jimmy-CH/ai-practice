from app.config import settings


def test_settings_defaults():
    assert settings.CHUNK_SIZE == 800
    assert settings.CHUNK_OVERLAP == 100
    assert settings.RESEARCH_TOP_K == 5
    assert settings.MAX_UPLOAD_MB == 20
    assert settings.DEEPSEEK_MODEL == "deepseek-chat"


def test_database_url_is_async_sqlite():
    assert settings.DATABASE_URL.startswith("sqlite+aiosqlite:///")
    assert settings.DATABASE_URL.endswith("app.db")
