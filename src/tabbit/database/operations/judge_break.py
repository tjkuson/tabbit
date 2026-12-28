from sqlalchemy import delete
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.judge import check_judges
from tabbit.database.schemas.judge import Judge


async def list_breaking_judges(
    session: AsyncSession,
    tournament_id: int,
) -> list[Judge]:
    judge_models = await session.scalars(
        select(models.Judge)
        .join(models.BreakingJudge)
        .where(models.BreakingJudge.tournament_id == tournament_id)
        .order_by(func.lower(models.Judge.name), models.Judge.id),
    )
    return [judge_model.to_schema() for judge_model in judge_models]


async def set_judge_break(
    session: AsyncSession,
    tournament_id: int,
    judge_ids: set[int],
) -> None:
    """Choose the judges in a tournament's judge break, in place of any before.

    Raises:
        TabbitJudgesNotFoundError: If a judge is not in the tournament.
    """
    await check_judges(session, tournament_id, judge_ids)
    await session.execute(
        delete(models.BreakingJudge).where(
            models.BreakingJudge.tournament_id == tournament_id,
        ),
    )
    session.add_all(
        models.BreakingJudge(judge_id=judge_id, tournament_id=tournament_id)
        for judge_id in judge_ids
    )
    await session.flush()
