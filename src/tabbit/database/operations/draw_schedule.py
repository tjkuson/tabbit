"""How a tournament draws its preliminary rounds."""

from collections.abc import Collection

from sqlalchemy import case
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.tournament import Tournament
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import RoundKind
from tabbit.debating.teams import TeamKind


async def get_draw_schedule(session: AsyncSession, tournament_id: int) -> DrawSchedule:
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    schedules = await list_draw_schedules(session, [tournament_model.to_schema()])
    return schedules[tournament_id]


async def list_draw_schedules(
    session: AsyncSession,
    tournaments: Collection[Tournament],
) -> dict[int, DrawSchedule]:
    """Give how each of these tournaments draws its preliminary rounds, by its ID."""
    team_counts = await _count_teams_at_starts(
        session,
        [tournament.id for tournament in tournaments],
    )
    return {
        tournament.id: tournament.regulations.draw_schedule(team_counts[tournament.id])
        for tournament in tournaments
    }


async def is_drawn_in_advance(session: AsyncSession, tournament_id: int) -> bool:
    return await get_draw_schedule(session, tournament_id) == DrawnInAdvance()


async def count_teams_at_start(session: AsyncSession, tournament_id: int) -> int:
    """Count the teams that a tournament started with, or would if it did so now.

    It starts when the first draw is made. A team that has withdrawn from all of the
    preliminary rounds is not one of them.
    """
    team_counts = await _count_teams_at_starts(session, [tournament_id])
    return team_counts[tournament_id]


async def _count_teams_at_starts(
    session: AsyncSession,
    tournament_ids: Collection[int],
) -> dict[int, int]:
    is_started = exists().where(
        models.Debate.tournament_id == models.Tournament.id,
        models.Debate.round_kind == RoundKind.PRELIMINARY,
    )
    first_round_id = (
        select(models.Round.id)
        .where(
            models.Round.tournament_id == models.Tournament.id,
            models.Round.kind == RoundKind.PRELIMINARY,
        )
        .order_by(models.Round.sequence)
        .limit(1)
        .correlate(models.Tournament)
        .scalar_subquery()
    )
    misses_every_round = exists().where(
        models.TeamWithdrawal.team_id == models.Team.id,
        models.TeamWithdrawal.round_id == first_round_id,
    )
    teams_now = (
        select(func.count(models.Team.id))
        .where(
            models.Team.tournament_id == models.Tournament.id,
            models.Team.kind == TeamKind.COMPETING,
            ~misses_every_round,
        )
        .correlate(models.Tournament)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(
            models.Tournament.id,
            func.coalesce(
                case((is_started, models.TournamentStart.team_count)),
                teams_now,
            ),
        )
        .outerjoin(
            models.TournamentStart,
            models.TournamentStart.tournament_id == models.Tournament.id,
        )
        .where(models.Tournament.id.in_(tournament_ids)),
    )
    return {tournament_id: team_count for tournament_id, team_count in rows}


async def record_start(session: AsyncSession, tournament_id: int) -> None:
    """Record how many teams a tournament started with, if this is its first draw."""
    team_count = await count_teams_at_start(session, tournament_id)
    await session.merge(
        models.TournamentStart(tournament_id=tournament_id, team_count=team_count),
    )
