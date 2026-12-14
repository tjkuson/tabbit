import contextlib
from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import URL
from sqlalchemy import event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import ConnectionPoolEntry

from tabbit.config.settings import settings
from tabbit.database.models import Base


@contextlib.asynccontextmanager
async def open_engine(database_url: str | URL) -> AsyncGenerator[AsyncEngine]:
    """Open a database engine, and release its connections on exit."""
    engine = create_async_engine(database_url)

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(
        connection: DBAPIConnection,
        _record: ConnectionPoolEntry,
    ) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    try:
        yield engine
    finally:
        await engine.dispose()


async def create_schema(engine: AsyncEngine) -> None:
    """Create any tables that do not exist yet.

    Existing tables are left as they are, even if their models have since
    changed.
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_engine() -> AsyncGenerator[AsyncEngine]:
    """Yield an engine for the configured database."""
    async with open_engine(settings.database_url) as engine:
        yield engine


async def get_session(
    engine: Annotated[AsyncEngine, Depends(get_engine, scope="lifespan")],
) -> AsyncGenerator[AsyncSession]:
    """Yield an async database session."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


type SessionDep = Annotated[AsyncSession, Depends(get_session)]
