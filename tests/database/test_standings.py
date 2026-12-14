import contextlib
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.standings import get_standings
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine


@pytest.mark.asyncio
async def test_teams_cannot_be_deleted_while_standings_load(tmp_path: Path) -> None:
    """Every query for the standings sees the same data."""
    database = tmp_path / "tabbit.db"
    errors: list[str] = []

    def delete_teams(*_args: object) -> None:
        with contextlib.closing(
            sqlite3.connect(database, timeout=0, autocommit=True),
        ) as other_client:
            try:
                other_client.execute("DELETE FROM team")
            except sqlite3.OperationalError as exc:
                errors.append(exc.sqlite_errorname)

    async with open_engine(f"sqlite+aiosqlite:///{database}") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            session.add(models.Tournament(id=1, name="Manchester IV", slug="miv"))
            await session.flush()
            session.add(models.Team(id=1, name="Zagreb A", tournament_id=1))
            await session.commit()

        async with AsyncSession(engine) as session:
            event.listen(
                session.sync_session,
                "loaded_as_persistent",
                delete_teams,
                once=True,
            )
            await get_standings(session, tournament_id=1)

    assert errors == ["SQLITE_BUSY"]


@pytest.mark.asyncio
async def test_standings_do_not_hold_up_later_changes(tmp_path: Path) -> None:
    """Other sessions can save changes once the standings have been loaded."""
    async with open_engine(f"sqlite+aiosqlite:///{tmp_path / 'tabbit.db'}") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as reader, AsyncSession(engine) as writer:
            writer.add(models.Tournament(id=1, name="Manchester IV", slug="miv"))
            await writer.commit()
            before = await get_standings(reader, tournament_id=1)

            writer.add(models.Team(id=1, name="Zagreb A", tournament_id=1))
            await writer.commit()
            after = await get_standings(reader, tournament_id=1)

    assert before == []
    assert after is not None
    assert [team.team_id for team in after] == [1]
