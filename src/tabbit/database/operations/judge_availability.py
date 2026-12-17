from collections.abc import Collection
from collections.abc import Mapping

from sqlalchemy import delete
from sqlalchemy import func
from sqlalchemy import insert
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.judge import list_judges_in_tournament
from tabbit.database.schemas.judge import JudgeAvailability
from tabbit.debating.british_parliamentary import Progress
from tabbit.exceptions import TabbitRoundFinishedError


async def list_judge_availability(
    session: AsyncSession,
    round_id: int,
) -> list[JudgeAvailability]:
    """List the tournament's judges in order of name, for one round."""
    round_model = await session.get_one(models.Round, round_id)
    unavailable_ids = await session.scalars(
        select(models.UnavailableJudge.judge_id).where(
            models.UnavailableJudge.round_id == round_id,
        ),
    )
    unavailable = set(unavailable_ids)
    all_judges = await list_judges_in_tournament(session, round_model.tournament_id)
    return [
        JudgeAvailability(judge=judge, is_available=judge.id not in unavailable)
        for judge in all_judges
    ]


async def list_judge_absences(
    session: AsyncSession,
    tournament_id: int,
) -> set[tuple[int, int]]:
    """List the round ID and judge ID of every round that a judge misses."""
    rows = await session.execute(
        select(
            models.UnavailableJudge.round_id,
            models.UnavailableJudge.judge_id,
        ).where(models.UnavailableJudge.tournament_id == tournament_id),
    )
    return {(round_id, judge_id) for round_id, judge_id in rows}


async def change_judge_availability(
    session: AsyncSession,
    round_ids: Collection[int],
    changes: Mapping[int, bool],
) -> None:
    """Make judges available or unavailable for rounds in their tournament.

    If any of the rounds cannot change, none of them do.

    Args:
        session: The database session to use for the operation.
        round_ids: The IDs of the rounds.
        changes: Whether each judge who changes is to be available, by judge ID.

    Raises:
        TabbitRoundFinishedError: If every debate in a round has a ballot.
    """
    debate_counts = await session.execute(
        select(
            func.count(),
            func.count().filter(models.Debate.ballot_revision > 0),
        )
        .where(models.Debate.round_id.in_(round_ids))
        .group_by(models.Debate.round_id),
    )
    rounds = [
        Progress(debates=debates, ballots=ballots) for debates, ballots in debate_counts
    ]
    if any(progress.is_finished for progress in rounds):
        raise TabbitRoundFinishedError

    await session.execute(
        delete(models.UnavailableJudge).where(
            models.UnavailableJudge.round_id.in_(round_ids),
            models.UnavailableJudge.judge_id.in_(changes),
        ),
    )
    unavailable_ids = [
        judge_id for judge_id, is_available in changes.items() if not is_available
    ]
    await session.execute(
        insert(models.UnavailableJudge).from_select(
            [
                models.UnavailableJudge.round_id,
                models.UnavailableJudge.judge_id,
                models.UnavailableJudge.tournament_id,
            ],
            select(models.Round.id, models.Judge.id, models.Judge.tournament_id)
            .join(
                models.Judge,
                models.Judge.tournament_id == models.Round.tournament_id,
            )
            .where(
                models.Round.id.in_(round_ids),
                models.Judge.id.in_(unavailable_ids),
            ),
        ),
    )
