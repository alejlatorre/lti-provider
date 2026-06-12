from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config import settings
from app.models.lti import *  # noqa: F401,F403  (registers tables with SQLModel.metadata)

engine = create_async_engine(settings.DATABASE_URL, echo=settings.DEBUG_MODE)
# SQLModel's AsyncSession adds the typed `.exec()` (returns model instances, not Rows).
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db() -> None:
    """Create all tables (no migrations — POC convenience)."""
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)


async def get_session() -> AsyncGenerator[AsyncSession]:
    """FastAPI dependency yielding an async DB session."""
    async with async_session() as session:
        yield session
