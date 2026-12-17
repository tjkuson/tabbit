from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.team_availability import misses_round
from tabbit.database.schemas.round import AvailableCounts
from tabbit.debating.judges import JudgeRole


async def count_available(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, AvailableCounts]:
    """Count the teams, judges, and rooms that each round can use, by round ID."""
    judge_misses_round = exists().where(
        models.UnavailableJudge.round_id == models.Round.id,
        models.UnavailableJudge.judge_id == models.Judge.id,
    )
    room_misses_round = exists().where(
        models.UnavailableRoom.round_id == models.Round.id,
        models.UnavailableRoom.room_id == models.Room.id,
    )
    teams = select(func.count(models.Team.id)).where(
        models.Team.tournament_id == tournament_id,
        ~misses_round(),
    )
    judges = select(func.count(models.Judge.id)).where(
        models.Judge.tournament_id == tournament_id,
        ~judge_misses_round.correlate(models.Round, models.Judge),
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
