from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.formats import operations_of
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawSchedule


async def get_draw_schedule(session: AsyncSession, tournament_id: int) -> DrawSchedule:
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    operations = operations_of(tournament_model.format)
    return await operations.get_draw_schedule(session, tournament_id)


async def is_drawn_in_advance(session: AsyncSession, tournament_id: int) -> bool:
    return await get_draw_schedule(session, tournament_id) == DrawnInAdvance()
