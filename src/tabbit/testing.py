"""Testing utilities."""

import contextlib
from collections.abc import AsyncGenerator
from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tabbit.asgi import setup_app
from tabbit.database.session import create_schema
from tabbit.database.session import get_engine
from tabbit.database.session import open_engine


async def _in_memory_engine() -> AsyncGenerator[AsyncEngine]:
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        yield engine


@contextlib.contextmanager
def http_client(*, raise_server_exceptions: bool = True) -> Generator[TestClient]:
    """Create an HTTP test client backed by an in-memory database.

    Args:
        raise_server_exceptions: Whether a bug in the server fails the test, rather
            than being answered as it would be for a real client.
    """
    app = setup_app()
    app.dependency_overrides[get_engine] = _in_memory_engine
    with TestClient(
        app,
        raise_server_exceptions=raise_server_exceptions,
        backend_options={"use_uvloop": True},
    ) as client:
        yield client
