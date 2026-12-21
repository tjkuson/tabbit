import contextlib
import http
from collections.abc import AsyncGenerator
from typing import Annotated
from typing import final

from fastapi import Depends
from fastapi import Request
from sqlalchemy import URL
from sqlalchemy import event
from sqlalchemy import text
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import ConnectionPoolEntry

from tabbit.config.settings import settings
from tabbit.database.models import Base
from tabbit.exceptions import TabbitError


@final
class TabbitDatabaseVersionError(TabbitError):
    pass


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
    """Create the tables in a new database, or check the ones in an existing one.

    Raises:
        TabbitDatabaseVersionError: If the database was made by a version of Tabbit
            with different tables.
    """
    async with engine.begin() as conn:
        await conn.execute(text("BEGIN IMMEDIATE"))
        existing = await _read_schema(conn)
        if existing == set():
            await conn.run_sync(Base.metadata.create_all)
            return

    async with (
        open_engine("sqlite+aiosqlite:///:memory:") as new_engine,
        new_engine.begin() as conn,
    ):
        await conn.run_sync(Base.metadata.create_all)
        expected = await _read_schema(conn)
    if existing != expected:
        raise TabbitDatabaseVersionError


async def _read_schema(conn: AsyncConnection) -> set[str]:
    """Read the SQL statements that made the tables, apart from SQLite's own."""
    statements = await conn.scalars(
        text("SELECT sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'"),
    )
    return set(statements)


async def get_engine() -> AsyncGenerator[AsyncEngine]:
    """Yield an engine for the configured database."""
    async with open_engine(settings.database_url) as engine:
        yield engine


@contextlib.asynccontextmanager
async def get_session(
    request: Request,
    engine: Annotated[AsyncEngine, Depends(get_engine, scope="lifespan")],
) -> AsyncGenerator[AsyncSession]:
    """Run a request in one transaction, undoing its changes if it raises.

    A request that can make changes takes the write lock before it reads anything,
    so that whatever it checks is still true when it saves. It waits if another
    request has the lock, and fails if the wait is too long.
    """
    begin = "BEGIN" if request.method == http.HTTPMethod.GET else "BEGIN IMMEDIATE"
    async with AsyncSession(engine) as session, session.begin():
        await session.execute(text(begin))
        yield session


type SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
