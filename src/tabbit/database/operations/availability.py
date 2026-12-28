from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.judge import check_judges
from tabbit.database.operations.judge_availability import change_judge_availability
from tabbit.database.operations.judge_availability import (
    misses_round as judge_misses_round,
)
from tabbit.database.operations.room import check_rooms
from tabbit.database.operations.room_allocation import change_room_availability
from tabbit.database.operations.team import check_teams
from tabbit.database.operations.team_availability import change_team_availability
from tabbit.database.operations.team_availability import (
    misses_round as team_misses_round,
)
from tabbit.database.schemas.round import AvailabilityChanges
from tabbit.database.schemas.round import AvailableCounts
from tabbit.debating.judges import JudgeRole


async def count_available(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, AvailableCounts]:
    room_misses_round = exists().where(
        models.UnavailableRoom.round_id == models.Round.id,
        models.UnavailableRoom.room_id == models.Room.id,
    )
    teams = select(func.count(models.Team.id)).where(
        models.Team.tournament_id == tournament_id,
        ~team_misses_round(),
    )
    judges = select(func.count(models.Judge.id)).where(
        models.Judge.tournament_id == tournament_id,
        ~judge_misses_round(),
    )
    chairs = judges.where(models.Judge.highest_role == JudgeRole.CHAIR)
    rooms = select(func.count(models.Room.id)).where(
        models.Room.tournament_id == tournament_id,
        ~room_misses_round.correlate(models.Round, models.Room),
    )
    rows = await session.execute(
        select(
            models.Round.id,
            teams.correlate(models.Round).scalar_subquery(),
            judges.correlate(models.Round).scalar_subquery(),
            chairs.correlate(models.Round).scalar_subquery(),
            rooms.correlate(models.Round).scalar_subquery(),
        ).where(models.Round.tournament_id == tournament_id),
    )
    return {
        round_id: AvailableCounts(
            teams=team_count,
            judges=judge_count,
            chairs=chair_count,
            rooms=room_count,
        )
        for round_id, team_count, judge_count, chair_count, room_count in rows
    }


async def change_availability(
    session: AsyncSession,
    round_id: int,
    changes: AvailabilityChanges,
) -> None:
    """Change which teams, judges, and rooms are available for a round.

    If any of them cannot change, none of them do.

    Raises:
        TabbitTeamsNotFoundError: If a team is not in the tournament.
        TabbitJudgesNotFoundError: If a judge is not in the tournament.
        TabbitRoomsNotFoundError: If a room is not in the tournament.
        TabbitEliminationRoundError: If a team changes for an elimination round.
        TabbitRoundDrawnError: If a team changes for a round that has debates.
        TabbitRoundFinishedError: If a judge or a room changes for a round that has
            every result.
        TabbitRoomShortageError: If a debate would be left without a room.
    """
    round_model = await session.get_one(models.Round, round_id)
    await check_teams(session, round_model.tournament_id, changes.teams)
    await check_judges(session, round_model.tournament_id, changes.judges)
    await check_rooms(session, round_model.tournament_id, changes.rooms)
    async with session.begin_nested():
        if len(changes.teams) > 0:
            await change_team_availability(session, [round_id], changes.teams)
        if len(changes.judges) > 0:
            await change_judge_availability(session, [round_id], changes.judges)
        if len(changes.rooms) > 0:
            await change_room_availability(session, [round_id], changes.rooms)
