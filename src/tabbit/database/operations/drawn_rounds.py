from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.debating.rounds import RoundKind


async def is_any_round_drawn(
    session: AsyncSession,
    tournament_id: int,
    kind: RoundKind,
) -> bool:
    is_drawn = await session.scalars(
        select(
            select(models.Debate.id)
            .join(models.Debate.round)
            .where(
                models.Round.tournament_id == tournament_id,
                models.Round.kind == kind,
            )
            .exists(),
        ),
    )
    return is_drawn.one()
