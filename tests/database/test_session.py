import pytest

from tabbit.config.settings import settings
from tabbit.database.session import SessionManager
from tabbit.database.session import get_session_manager


@pytest.mark.asyncio
async def test_get_session_manager_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_session_manager creates a SessionManager from settings and closes it."""
    monkeypatch.setattr(settings, "database_url", "sqlite+aiosqlite:///:memory:")
    gen = get_session_manager()
    manager = await anext(gen)
    assert isinstance(manager, SessionManager)
    assert manager.engine.url.drivername == "sqlite+aiosqlite"
    assert manager.engine.url.database == ":memory:"

    with pytest.raises(StopAsyncIteration):
        await anext(gen)
