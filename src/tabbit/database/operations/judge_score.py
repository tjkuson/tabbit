from collections.abc import Collection

from sqlalchemy import ColumnElement
from sqlalchemy import delete
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from tabbit.database import models
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.operations.round import round_order
from tabbit.database.schemas.judge import ScoreChange
from tabbit.debating.rounds import RoundKind


def score_in_round() -> ColumnElement[int]:
    """Give a judge's score in a round, in a query that has both.

    It is the score after the latest earlier round that changed it, or else the
    base score.
    """
    changed_after = aliased(models.Round)
    was_elimination, sequence = round_order(changed_after)
    latest_change = (
        select(models.JudgeScoreChange.score)
        .join(changed_after, changed_after.id == models.JudgeScoreChange.round_id)
        .where(
            models.JudgeScoreChange.judge_id == models.Judge.id,
            tuple_(was_elimination, sequence) < tuple_(*round_order()),
        )
        .order_by(was_elimination.desc(), sequence.desc())
        .limit(1)
        .correlate(models.Judge, models.Round)
    )
    return func.coalesce(latest_change.scalar_subquery(), models.Judge.base_score)


async def list_latest_scores(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, int]:
    """Give the score that each of a tournament's judges has after every round."""
    return await _list_scores_after(session, tournament_id, list(RoundKind))


async def list_scores_after_preliminary_rounds(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, int]:
    return await _list_scores_after(session, tournament_id, [RoundKind.PRELIMINARY])


async def count_score_changes_after_round(session: AsyncSession, round_id: int) -> int:
    counts = await session.scalars(
        select(func.count()).where(models.JudgeScoreChange.round_id == round_id),
    )
    return counts.one()


async def list_score_changes(session: AsyncSession, judge_id: int) -> list[ScoreChange]:
    """List the rounds after which a judge's score changed, in the order held."""
    change_models = await session.scalars(
        select(models.JudgeScoreChange)
        .join(models.Round, models.Round.id == models.JudgeScoreChange.round_id)
        .where(models.JudgeScoreChange.judge_id == judge_id)
        .order_by(*round_order()),
    )
    return [change_model.to_schema() for change_model in change_models]


async def get_score_change(
    session: AsyncSession,
    judge_id: int,
    round_id: int,
) -> ScoreChange | None:
    change_model = await session.get(
        models.JudgeScoreChange,
        {"judge_id": judge_id, "round_id": round_id},
    )
    if change_model is None:
        return None

    return change_model.to_schema()


async def change_score_after_round(
    session: AsyncSession,
    judge_id: int,
    change: ScoreChange,
) -> None:
    """Set the score that a judge has after a round, until a later change.

    Raises:
        TabbitRoundNotFoundError: If the judge's tournament does not have the round.
    """
    judge_model = await session.get_one(models.Judge, judge_id)
    round_model = await session.get(models.Round, change.round_id)
    if round_model is None or round_model.tournament_id != judge_model.tournament_id:
        raise TabbitRoundNotFoundError

    await session.merge(
        models.JudgeScoreChange(
            judge_id=judge_id,
            round_id=change.round_id,
            tournament_id=judge_model.tournament_id,
            score=change.score,
        ),
    )
    await session.flush()


async def delete_score_change(
    session: AsyncSession,
    judge_id: int,
    round_id: int,
) -> int | None:
    return await session.scalar(
        delete(models.JudgeScoreChange)
        .where(
            models.JudgeScoreChange.judge_id == judge_id,
            models.JudgeScoreChange.round_id == round_id,
        )
        .returning(models.JudgeScoreChange.round_id),
    )


async def _list_scores_after(
    session: AsyncSession,
    tournament_id: int,
    round_kinds: Collection[RoundKind],
) -> dict[int, int]:
    """Give the score that each judge has after the rounds of some kinds."""
    is_elimination, sequence = round_order()
    latest_change = (
        select(models.JudgeScoreChange.score)
        .join(models.Round, models.Round.id == models.JudgeScoreChange.round_id)
        .where(
            models.JudgeScoreChange.judge_id == models.Judge.id,
            models.Round.kind.in_(round_kinds),
        )
        .order_by(is_elimination.desc(), sequence.desc())
        .limit(1)
        .correlate(models.Judge)
    )
    rows = await session.execute(
        select(
            models.Judge.id,
            func.coalesce(latest_change.scalar_subquery(), models.Judge.base_score),
        ).where(models.Judge.tournament_id == tournament_id),
    )
    return dict(rows.all())
