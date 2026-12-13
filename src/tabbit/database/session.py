import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated
from typing import Self
from typing import final

from fastapi import Depends
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import ConnectionPoolEntry

from tabbit.config.settings import Settings
from tabbit.config.settings import settings
from tabbit.database.models import Base


@final
class SessionManager:
    """Database session manager.

    Provides a centralized way to create and manage async database
    sessions. It configures the database and session factory according
    to the provided settings.

    Use it as an async context manager to release its database
    connections on exit.

    Attributes:
        engine: An async engine for database connections.
        sessionmaker: An async session factory for creating new database
            sessions.
    """

    def __init__(
        self,
        database_url: str,
    ) -> None:
        """Initialize a new session manager.

        Args:
            database_url: Database connection URL in SQLAlchemy format.
        """
        self.engine = create_async_engine(
            database_url,
        )

        @event.listens_for(self.engine.sync_engine, "connect")
        def enable_foreign_keys(
            dbapi_conn: sqlite3.Connection,
            _connection_record: ConnectionPoolEntry,
        ) -> None:
            """Enable foreign key support for SQLite connections."""
            cursor = dbapi_conn.cursor()
            _ = cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self.sessionmaker = async_sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
    ) -> Self:
        """Create a session manager from a settings instance.

        Args:
            settings: Tabbit settings.

        Returns:
            A session manager configured in turn.
        """
        database_url = str(settings.database_url)
        return cls(database_url)

    async def create_schema(self) -> None:
        """Create any tables that do not exist yet.

        Existing tables are left as they are, even if their models have
        since changed.
        """
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession]:
        """Yield an async database session."""
        async with self.sessionmaker() as session:
            yield session

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        await self.engine.dispose()


async def get_session_manager() -> AsyncGenerator[SessionManager]:
    """Create and manage the database session manager for the app lifespan."""
    async with SessionManager.from_settings(settings) as manager:
        yield manager


async def get_session(
    session_manager: Annotated[
        SessionManager,
        Depends(get_session_manager, scope="lifespan"),
    ],
) -> AsyncGenerator[AsyncSession]:
    """Yield an async database session for the current request."""
    async with session_manager.session() as session:
        yield session


type SessionDep = Annotated[AsyncSession, Depends(get_session)]
