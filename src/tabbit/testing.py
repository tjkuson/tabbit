"""Testing utilities."""

import contextlib
from collections.abc import AsyncGenerator

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import Receive
from starlette.types import Scope
from starlette.types import Send

from tabbit.asgi import setup_app
from tabbit.database.session import create_schema
from tabbit.database.session import get_engine
from tabbit.database.session import open_engine


async def _in_memory_engine() -> AsyncGenerator[AsyncEngine]:
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        yield engine


@contextlib.asynccontextmanager
async def http_client() -> AsyncGenerator[httpx.AsyncClient]:
    """Create an async HTTP test client backed by an in-memory database."""
    app = setup_app()
    app.dependency_overrides[get_engine] = _in_memory_engine
    async with app.router.lifespan_context(app) as lifespan_state:
        assert lifespan_state is not None

        async def _asgi_app(scope: Scope, receive: Receive, send: Send) -> None:
            scope["state"] = dict(lifespan_state)
            await app(scope, receive, send)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_asgi_app),
            base_url="http://test",
        ) as client:
            yield client
