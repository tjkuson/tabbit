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
from tabbit.database.operations.judge_score import score_in_round
from tabbit.database.schemas.judge import JudgeAvailability
from tabbit.debating.judges import Availability
from tabbit.debating.rounds import Progress
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitRoundFinishedError


def misses_round() -> ColumnElement[bool]:
    """Say whether a judge misses a round, in a query that has both."""
    return or_(_is_unticked(), _is_not_in_judge_break())


def _is_unticked() -> ColumnElement[bool]:
    is_unticked = exists().where(
        models.UnavailableJudge.round_id == models.Round.id,
        models.UnavailableJudge.judge_id == models.Judge.id,
    )
    return is_unticked.correlate(models.Round, models.Judge)


def _is_not_in_judge_break() -> ColumnElement[bool]:
    is_elimination = models.Round.kind == RoundKind.ELIMINATION
    has_judge_break = exists().where(
        models.BreakingJudge.tournament_id == models.Judge.tournament_id,
    )
    is_breaking = exists().where(models.BreakingJudge.judge_id == models.Judge.id)
    return and_(
        is_elimination,
        has_judge_break.correlate(models.Judge),
        ~is_breaking.correlate(models.Judge),
    )


async def list_judge_ids_missing_round(
    session: AsyncSession,
    round_id: int,
) -> set[int]:
    judge_ids = await session.scalars(
        select(models.Judge.id)
        .join(models.Round, models.Round.tournament_id == models.Judge.tournament_id)
        .where(models.Round.id == round_id, misses_round()),
    )
    return set(judge_ids)


async def list_judge_availability(
    session: AsyncSession,
    round_id: int,
) -> list[JudgeAvailability]:
    """List the tournament's judges in order of name, and who can judge in a round."""
    rows = await session.execute(
        select(
            models.Judge,
            _is_not_in_judge_break(),
            _is_unticked(),
            score_in_round(),
        )
        .join(models.Round, models.Round.tournament_id == models.Judge.tournament_id)
        .where(models.Round.id == round_id)
        .order_by(func.lower(models.Judge.name), models.Judge.id),
    )
    availability = []
    for judge_model, is_not_in_judge_break, is_unticked, score in rows:
        if is_not_in_judge_break:
            of_judge = Availability.NOT_IN_JUDGE_BREAK
        elif is_unticked:
            of_judge = Availability.UNAVAILABLE
        else:
            of_judge = Availability.AVAILABLE
        entry = JudgeAvailability(
            judge=judge_model.to_schema(),
            availability=of_judge,
            score_in_round=score,
        )
        availability.append(entry)
    return availability


async def list_judge_absences(
    session: AsyncSession,
    tournament_id: int,
) -> set[tuple[int, int]]:
    """List the round ID and judge ID of every round that a judge is unticked for."""
    rows = await session.execute(
        select(
            models.UnavailableJudge.round_id,
            models.UnavailableJudge.judge_id,
        ).where(models.UnavailableJudge.tournament_id == tournament_id),
    )
    return {(round_id, judge_id) for round_id, judge_id in rows}


async def list_judges_not_in_judge_break(
    session: AsyncSession,
    tournament_id: int,
) -> set[tuple[int, int]]:
    """List the round ID and judge ID wherever the judge break keeps a judge out."""
    rows = await session.execute(
        select(models.Round.id, models.Judge.id)
        .join(models.Judge, models.Judge.tournament_id == models.Round.tournament_id)
        .where(
            models.Round.tournament_id == tournament_id,
            _is_not_in_judge_break(),
        ),
    )
    return {(round_id, judge_id) for round_id, judge_id in rows}


async def change_judge_availability(
    session: AsyncSession,
    round_ids: Collection[int],
    changes: Mapping[int, bool],
) -> None:
    """Make judges available or unavailable for rounds in their tournament.

    `changes` says whether each judge who changes is to be available, by judge ID.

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
