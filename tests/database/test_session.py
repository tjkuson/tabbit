from pathlib import Path

import pytest

from tabbit.config.settings import Settings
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


@pytest.mark.asyncio
async def test_database_is_created_in_data_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Characters that are special in URLs can appear in the data directory.

    The database location is configured as a URL, so an unescaped path
    would silently put the database somewhere else.
    """
    monkeypatch.delenv("TABBIT_DATABASE_URL", raising=False)
    data_dir = tmp_path / "IV? 100%25 #1"
    data_dir.mkdir()

    async with SessionManager.from_settings(Settings(data_dir=data_dir)) as manager:
        await manager.create_schema()

    assert (data_dir / "tabbit.db").exists()
