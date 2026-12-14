import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.enums import RoundStatus
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine
from tabbit.debating.british_parliamentary import DebatePosition


@pytest.mark.asyncio
@pytest.mark.parametrize("slug", ["", "zagreb open"])
async def test_database_refuses_an_invalid_slug(slug: str) -> None:
    """A slug that skips the API's checks is still refused."""
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            session.add(models.Tournament(name="Zagreb Open", slug=slug))

            with pytest.raises(IntegrityError, match="ck_tournament_slug"):
                await session.commit()


@pytest.mark.asyncio
async def test_team_cannot_be_in_two_debates_in_a_round() -> None:
    """Two people could otherwise save two draws by drawing at the same time."""
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            session.add(models.Tournament(id=1, name="Zagreb Open", slug="zagrebopen"))
            await session.flush()
            session.add(models.Team(id=1, name="Manchester A", tournament_id=1))
            session.add(
                models.Round(
                    id=1,
                    name="Round 1",
                    sequence=1,
                    status=RoundStatus.DRAFT,
                    tournament_id=1,
                ),
            )
            await session.flush()
            session.add_all(
                models.Debate(id=debate_id, round_id=1) for debate_id in (1, 2)
            )
            await session.flush()

            with pytest.raises(IntegrityError, match=r"debate_team\.round_id"):
                await session.execute(
                    insert(models.DebateTeam),
                    [
                        {
                            "tournament_id": 1,
                            "round_id": 1,
                            "debate_id": debate_id,
                            "team_id": 1,
                            "position": DebatePosition.OPENING_GOVERNMENT,
                        }
                        for debate_id in (1, 2)
                    ],
                )
