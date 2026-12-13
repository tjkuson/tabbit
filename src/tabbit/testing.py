"""Testing utilities."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from starlette.types import Receive
from starlette.types import Scope
from starlette.types import Send

from tabbit.asgi import setup_app
from tabbit.database.session import SessionManager
from tabbit.database.session import get_session_manager


async def _test_session_manager() -> AsyncGenerator[SessionManager]:
    async with SessionManager("sqlite+aiosqlite:///:memory:") as manager:
        await manager.create_schema()
        yield manager


@asynccontextmanager
async def http_client() -> AsyncGenerator[httpx.AsyncClient]:
    """Create an async HTTP test client backed by an in-memory database."""
    app = setup_app()
    app.dependency_overrides[get_session_manager] = _test_session_manager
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
