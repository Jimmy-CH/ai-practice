from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


class Base(DeclarativeBase):
    pass


_engine = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _set_sqlite_pragma(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def _ensure_sqlite_dir() -> None:
    """文件型 SQLite 的父目录必须存在，否则连接时报 unable to open database file。"""
    url = make_url(settings.DATABASE_URL)
    if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:"):
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)


def get_engine():
    global _engine
    if _engine is None:
        _ensure_sqlite_dir()
        _engine = create_async_engine(settings.DATABASE_URL)
        event.listen(_engine.sync_engine, "connect", _set_sqlite_pragma)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


async def get_db():
    async with get_sessionmaker()() as session:
        yield session


def reset_engine() -> None:
    """仅允许在引擎已释放时重置；存在连接池时必须先 await dispose_engine()，否则会泄漏连接。"""
    global _session_factory
    if _engine is not None:
        raise RuntimeError("请先 await dispose_engine() 再 reset_engine()")
    _session_factory = None


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None
