import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.enums import RoundStatus
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine
from tabbit.debating.british_parliamentary import Debate
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.exceptions import TabbitBallotError


def test_ballot_missing_a_team_is_an_error() -> None:
    """Loading a ballot fails if one of its teams has no speeches."""
    debate = models.Debate(
        teams=[
            models.DebateTeam(
                team_id=1,
                position=DebatePosition.OPENING_GOVERNMENT,
                pulled_up=False,
                speeches=[
                    models.Speech(sequence=1, speaker_id=1, points=75),
                    models.Speech(sequence=2, speaker_id=2, points=76),
                ],
            ),
            models.DebateTeam(
                team_id=2,
                position=DebatePosition.OPENING_OPPOSITION,
                pulled_up=False,
                speeches=[],
            ),
            models.DebateTeam(
                team_id=3,
                position=DebatePosition.CLOSING_GOVERNMENT,
                pulled_up=False,
                speeches=[],
            ),
            models.DebateTeam(
                team_id=4,
                position=DebatePosition.CLOSING_OPPOSITION,
                pulled_up=False,
                speeches=[],
            ),
        ],
    )

    with pytest.raises(TabbitBallotError, match="all four teams"):
        debate.to_domain()


def test_debate_model_keeps_its_pull_ups() -> None:
    """A debate's model keeps which teams were pulled up, for later draws to count."""
    drawn = Debate(
        team_ids=frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True)),
        pulled_up=frozenset({4}),
    )

    saved = models.Debate.from_domain(models.Round(id=2, tournament_id=1), drawn)

    assert saved.to_domain() == drawn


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
                            "pulled_up": False,
                        }
                        for debate_id in (1, 2)
                    ],
                )
