"""Counting the changes to who is in a debate, and to what came of it.

These are changes to its teams or their positions, its toss, and its result, and the
withdrawal or return of a team in it. Whoever changes its teams, toss, or result says
which revision of the debate they saw, so that nobody undoes a change without knowing.
Its room and its judges have nothing to do with it.
"""

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.rounds import TabbitDebateChangedError


def check_revision(details: DebateDetails, revision: int) -> None:
    if revision != details.revision:
        raise TabbitDebateChangedError


async def record_change(session: AsyncSession, debate_id: int) -> None:
    await session.execute(
        update(models.Debate)
        .where(models.Debate.id == debate_id)
        .values(revision=models.Debate.revision + 1),
    )
