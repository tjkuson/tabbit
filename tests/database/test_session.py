import asyncio
import http
from pathlib import Path

import pytest
from fastapi import Request
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from tabbit.database.models import Tournament
from tabbit.database.operations.tournament import create_tournament
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.session import create_schema
from tabbit.database.session import get_session
from tabbit.database.session import open_engine
from tabbit.debating.formats import Format
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule


async def _add_next_tournament(engine: AsyncEngine) -> None:
    """Count the tournaments, then add one with that number, in a single request."""
    request = Request({"type": "http", "method": http.HTTPMethod.POST})
    async with get_session(request, engine) as session:
        count = await session.scalar(select(func.count(Tournament.id)))
        tournament = TournamentCreate(
            name="Manchester IV",
            abbreviation=None,
            slug=f"iv{count}",
            same_institution_rule=SameInstitutionRule.NEVER,
            panel_institution_rule=PanelInstitutionRule.AVOID,
            feedback_expectations=Format.BRITISH_PARLIAMENTARY.rules.usual_feedback,
            regulations=british_parliamentary.Regulations(),
        )
        await create_tournament(session, tournament)


@pytest.mark.asyncio
async def test_overlapping_changes_take_turns(tmp_path: Path) -> None:
    """Every change made at the same time is saved, and sees the ones before it."""
    async with open_engine(f"sqlite+aiosqlite:///{tmp_path / 'tabbit.db'}") as engine:
        await create_schema(engine)
        async with asyncio.TaskGroup() as tg:
            for _ in range(10):
                tg.create_task(_add_next_tournament(engine))
        async with engine.connect() as connection:
            count = await connection.scalar(select(func.count(Tournament.id)))

    assert count == 10


@pytest.mark.asyncio
async def test_change_is_saved_while_a_read_is_open(tmp_path: Path) -> None:
    """A request that is slow to answer does not stop another from saving."""
    reading = Request({"type": "http", "method": http.HTTPMethod.GET})
    async with open_engine(f"sqlite+aiosqlite:///{tmp_path / 'tabbit.db'}") as engine:
        await create_schema(engine)
        async with get_session(reading, engine) as session:
            await session.scalar(select(func.count(Tournament.id)))
            await _add_next_tournament(engine)
        async with engine.connect() as connection:
            count = await connection.scalar(select(func.count(Tournament.id)))

    assert count == 1
