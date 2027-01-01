import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.tournament import create_tournament
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine
from tabbit.debating.formats import Format
from tabbit.debating.formats import wsdc
from tabbit.debating.formats.british_parliamentary import Position
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import RoundKind
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TeamKind


async def _add_final(session: AsyncSession) -> None:
    """Announce a WSDC final between teams 1 and 2 before its toss.

    Team 3 is not in it.
    """
    await create_tournament(
        session,
        TournamentCreate(
            name="Manchester Schools",
            abbreviation=None,
            slug="schools",
            same_institution_rule=SameInstitutionRule.NEVER,
            panel_institution_rule=PanelInstitutionRule.AVOID,
            feedback_expectations=Format.WSDC.rules.usual_feedback,
            regulations=wsdc.Regulations(),
        ),
    )
    session.add_all(
        models.Team(
            tournament_id=1,
            name=name,
            kind=TeamKind.COMPETING,
            seeding_group=SeedingGroup.UNSEEDED,
        )
        for name in ("Manchester", "Imperial", "Zagreb")
    )
    session.add(models.Room(tournament_id=1, name="Room 3.204", sequence=1))
    final = models.Round(
        tournament_id=1,
        format=Format.WSDC,
        name="Final",
        sequence=1,
        kind=RoundKind.ELIMINATION,
        adjudication=Adjudication.OPEN,
        preparation_choice=PreparationChoice.USUAL,
        smallest_panel=3,
    )
    session.add(final)
    await session.flush()
    debate = models.Debate.from_draw(
        final,
        room_id=1,
        positions=TeamPositions.in_order(BracketPlace, [1, 2]),
        break_debate=None,
    )
    session.add_all([debate, models.AnnouncedDraw(round_id=1)])
    await session.flush()
    session.add(
        models.AnnouncedDebate(
            debate_id=1,
            round_id=1,
            room_name="Room 3.204",
        ),
    )
    await session.flush()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "row",
    [
        pytest.param(
            models.BritishParliamentaryEliminationResult(
                debate_id=1,
                round_kind=RoundKind.ELIMINATION,
                format=Format.WSDC,
            ),
            id="result of another format",
        ),
        pytest.param(
            models.WsdcWalkover(
                debate_id=1,
                round_kind=RoundKind.PRELIMINARY,
                format=Format.WSDC,
            ),
            id="result of a preliminary round",
        ),
        pytest.param(
            models.TeamWithdrawal(
                team_id=1,
                round_id=1,
                tournament_id=1,
                round_kind=RoundKind.ELIMINATION,
            ),
            id="withdrawal before a final",
        ),
        pytest.param(
            models.Toss(
                debate_id=1,
                round_kind=RoundKind.ELIMINATION,
                format=Format.WSDC,
                first_team_id=3,
            ),
            id="toss won by a team that is not in it",
        ),
        pytest.param(
            models.DebateTeam(
                debate_id=1,
                round_id=1,
                tournament_id=1,
                team_id=3,
                position=models.DebatePosition(
                    round_kind=RoundKind.ELIMINATION,
                    format=Format.WSDC,
                    position_name=Side.PROPOSITION.name,
                ),
            ),
            id="third team",
        ),
        pytest.param(
            models.AnnouncedTeam(
                debate_id=1,
                position_name=Position.OPENING_GOVERNMENT.name,
                team_id=1,
                round_id=1,
                tournament_id=1,
                round_kind=RoundKind.ELIMINATION,
                format=Format.WSDC,
            ),
            id="position of another format announced",
        ),
    ],
)
async def test_database_refuses_what_a_wsdc_final_cannot_have(
    row: models.Base,
) -> None:
    """The operations never save these, but a mistake in one of them could."""
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            await _add_final(session)
            session.add(row)

            with pytest.raises(IntegrityError):
                await session.flush()


@pytest.mark.asyncio
async def test_database_keeps_a_judge_with_feedback_on_their_debate() -> None:
    """Taking them off would otherwise delete the feedback."""
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            await _add_final(session)
            session.add(
                models.Judge(
                    tournament_id=1,
                    name="Dorothy Hodgkin",
                    highest_role=JudgeRole.CHAIR,
                    base_score=8,
                ),
            )
            await session.flush()
            session.add(
                models.DebateJudge(
                    debate_id=1,
                    judge_id=1,
                    round_id=1,
                    tournament_id=1,
                    role=JudgeRole.CHAIR,
                ),
            )
            await session.flush()
            session.add(
                models.FeedbackFromTeam(
                    debate_id=1,
                    team_id=1,
                    judge_id=1,
                    score=8,
                    comments="",
                ),
            )
            await session.flush()

            with pytest.raises(IntegrityError):
                await session.execute(delete(models.DebateJudge))
