import contextlib
from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import URL
from sqlalchemy import event
from sqlalchemy import text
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


@contextlib.asynccontextmanager
async def read_transaction(session: AsyncSession) -> AsyncGenerator[None]:
    """Open a transaction in which every query sees the same data.

    The transaction is begun by hand because the `sqlite3` driver, in its default
    mode, only begins one before a write. The session must not be in a transaction
    already.
    """
    async with session.begin():
        await session.execute(text("BEGIN"))
        yield


@contextlib.asynccontextmanager
async def write_transaction(session: AsyncSession) -> AsyncGenerator[None]:
    """Open a transaction that takes the write lock before it reads.

    Nothing can then change between what it reads and what it writes. The changes
    are committed when the block ends, and rolled back if it raises. The session
    must not be in a transaction already.
    """
    async with session.begin():
        await session.execute(text("BEGIN IMMEDIATE"))
        yield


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
