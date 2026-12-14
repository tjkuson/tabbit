from pathlib import Path

import pytest

from tabbit.config.settings import Settings
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine


@pytest.mark.asyncio
async def test_database_is_created_in_data_directory(
    tmp_path: Path,
) -> None:
    """Characters that are special in URLs can appear in the data directory.

    The path becomes part of the database URL, so leaving it unescaped
    would silently put the database somewhere else.
    """
    data_dir = tmp_path / "IV? 100%25 #1"
    data_dir.mkdir()

    async with open_engine(Settings(data_dir=data_dir).database_url) as engine:
        await create_schema(engine)

    assert (data_dir / "tabbit.db").exists()
