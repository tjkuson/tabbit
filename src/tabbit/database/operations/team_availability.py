from collections.abc import Collection
from collections.abc import Mapping

from sqlalchemy import ColumnElement
from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import insert
from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.schemas.team import TeamAvailability
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitEliminationRoundError


def misses_round() -> ColumnElement[bool]:
    """Say whether a team misses a round, in a query that has both.

    A drawn round has only the teams in its debates. An undrawn elimination round has
    none, because a team reaches one by breaking or advancing.
    """
    is_unavailable = exists().where(
        models.UnavailableTeam.round_id == models.Round.id,
        models.UnavailableTeam.team_id == models.Team.id,
    )
    is_elimination = models.Round.kind == RoundKind.ELIMINATION
    is_drawn = exists().where(models.Debate.round_id == models.Round.id)
    is_in_draw = exists().where(
        models.DebateTeam.round_id == models.Round.id,
        models.DebateTeam.team_id == models.Team.id,
    )
    return or_(
        is_unavailable.correlate(models.Round, models.Team),
        models.is_withdrawn_from(models.Team.id, models.Round.id),
        and_(
            or_(is_elimination, is_drawn.correlate(models.Round)),
            ~is_in_draw.correlate(models.Round, models.Team),
        ),
    )


async def list_team_availability(
    session: AsyncSession,
    round_id: int,
) -> list[TeamAvailability]:
    """List the tournament's teams in order of name, for one round."""
    rows = await session.execute(
        select(
            models.Team,
            misses_round(),
            models.is_withdrawn_from(models.Team.id, models.Round.id),
        )
        .join(models.Round, models.Round.tournament_id == models.Team.tournament_id)
        .where(models.Round.id == round_id)
        .order_by(func.lower(models.Team.name), models.Team.id),
    )
    return [
        TeamAvailability(
            team=team_model.to_schema(),
            is_available=not is_absent,
            has_withdrawn=has_withdrawn,
        )
        for team_model, is_absent, has_withdrawn in rows
    ]


async def list_withdrawn_teams(
    session: AsyncSession,
    tournament_id: int,
) -> set[tuple[int, int]]:
    """List the round ID and team ID of every round that a team withdrew before."""
    rows = await session.execute(
        select(models.Round.id, models.Team.id)
        .join(models.Team, models.Team.tournament_id == models.Round.tournament_id)
        .where(
            models.Round.tournament_id == tournament_id,
            models.is_withdrawn_from(models.Team.id, models.Round.id),
        ),
    )
    return {(round_id, team_id) for round_id, team_id in rows}


async def list_team_absences(
    session: AsyncSession,
    tournament_id: int,
) -> set[tuple[int, int]]:
    """List the round ID and team ID of every round that a team misses."""
    rows = await session.execute(
        select(models.Round.id, models.Team.id)
        .join(models.Team, models.Team.tournament_id == models.Round.tournament_id)
        .where(models.Round.tournament_id == tournament_id, misses_round()),
    )
    return {(round_id, team_id) for round_id, team_id in rows}


async def change_team_availability(
    session: AsyncSession,
    round_ids: Collection[int],
    changes: Mapping[int, bool],
) -> None:
    """Make teams available or unavailable for rounds in their tournament.

    `changes` says whether each team that changes is to be available, by team ID.

    Raises:
        TabbitEliminationRoundError: If a round is an elimination round.
        TabbitRoundDrawnError: If a round has debates.
    """
    is_any_elimination = await session.scalars(
        select(
            exists().where(
                models.Round.id.in_(round_ids),
                models.Round.kind == RoundKind.ELIMINATION,
            ),
        ),
    )
    if is_any_elimination.one():
        raise TabbitEliminationRoundError
    is_drawn = await session.scalars(
        select(exists().where(models.Debate.round_id.in_(round_ids))),
    )
    if is_drawn.one():
        raise TabbitRoundDrawnError

    await session.execute(
        delete(models.UnavailableTeam).where(
            models.UnavailableTeam.round_id.in_(round_ids),
            models.UnavailableTeam.team_id.in_(changes),
        ),
    )
    unavailable_ids = [
        team_id for team_id, is_available in changes.items() if not is_available
    ]
    await session.execute(
        insert(models.UnavailableTeam).from_select(
            [
                models.UnavailableTeam.round_id,
                models.UnavailableTeam.team_id,
                models.UnavailableTeam.tournament_id,
                models.UnavailableTeam.round_kind,
            ],
            select(
                models.Round.id,
                models.Team.id,
                models.Team.tournament_id,
                models.Round.kind,
            )
            .join(
                models.Team,
                models.Team.tournament_id == models.Round.tournament_id,
            )
            .where(
                models.Round.id.in_(round_ids),
                models.Team.id.in_(unavailable_ids),
            ),
        ),
    )
