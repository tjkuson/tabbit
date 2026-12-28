from collections.abc import Iterable
from typing import assert_never

from sqlalchemy import ColumnElement
from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations import (
    british_parliamentary as british_parliamentary_crud,
)
from tabbit.database.operations import wsdc as wsdc_crud
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.feedback import has_feedback
from tabbit.database.operations.revision import check_revision
from tabbit.database.operations.revision import record_change
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.round import Round
from tabbit.debating import british_parliamentary
from tabbit.debating import wsdc
from tabbit.debating.debates import Debate
from tabbit.debating.debates import Result
from tabbit.debating.debates import decide
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.rounds import RoundKind


async def check_result(
    session: AsyncSession,
    details: DebateDetails,
    result: Result,
    *,
    revision: int,
) -> Debate:
    """Decide a debate by a result that can be saved, without saving it.

    `details` must have been read in the same transaction. `revision` is the revision
    of the debate that this changes. It does not matter if the debate has the same
    result already.

    Raises:
        TabbitResultKindError: If the result is not of the kind that the debate
            takes.
        TabbitAdvancingCountError: If the result does not name as many teams as
            advance from the debate.
        TabbitNoWinnerError: If the result is a walkover that leaves an elimination
            debate without a winner.
        TabbitSidesNotSetError: If a panel is said to have decided the debate before
            the toss for sides.
        TabbitTeamWithdrewError: If the debate is a forfeit.
        TabbitTeamNotInDebateError: If the result says that a team was absent, and
            it is not in the debate.
        TabbitDebateChangedError: If the debate has a different revision.
        TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
            spoke for.
        TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate is said
            to have given a ballot, or to have been absent when its last result did not
            say so.
        TabbitJudgesWithoutBallotError: If a judge who has a vote is said to have done
            neither.
        TabbitDebateHasFeedbackError: If the result is a walkover, and somebody has
            given feedback on the debate.
        TabbitLaterRoundDrawnError: If the category's next round has been drawn, and
            the result changes which teams advance to it.
    """
    decided = decide(details.debate, result)
    if decided == details.debate:
        return decided
    check_revision(details, revision)

    match result:
        case british_parliamentary.PreliminaryResult():
            british_parliamentary_crud.check_preliminary_result(details, result)
        case british_parliamentary.EliminationResult():
            pass
        case wsdc.PanelDecision():
            await wsdc_crud.check_panel_decision(session, details, result)
        case wsdc.Walkover():
            if await has_feedback(session, details.id):
                raise TabbitDebateHasFeedbackError
        case _:  # pragma: no cover
            assert_never(result)

    match decided:
        case british_parliamentary.PreliminaryDebate() | wsdc.PreliminaryDebate():
            pass
        case (
            british_parliamentary.EliminationDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            await _check_later_rounds(session, details, decided.advancing_team_ids())
        case _:  # pragma: no cover
            assert_never(decided)
    return decided


async def save_result(
    session: AsyncSession,
    details: DebateDetails,
    result: Result,
    *,
    revision: int,
) -> None:
    """Save the result for a debate, if `check_result` does not refuse it."""
    decided = await check_result(session, details, result, revision=revision)
    if decided == details.debate:
        return

    await _remove_result(session, details)
    session.add(_new_result(details, result))
    await session.flush()


def _new_result(details: DebateDetails, result: Result) -> models.DebateResult:
    match result:
        case (
            british_parliamentary.PreliminaryResult()
            | british_parliamentary.EliminationResult()
        ):
            return british_parliamentary_crud.new_result(details, result)
        case wsdc.PanelDecision() | wsdc.Walkover():
            return wsdc_crud.new_result(details, result)
        case _:  # pragma: no cover
            assert_never(result)


async def delete_result(
    session: AsyncSession,
    details: DebateDetails,
    *,
    revision: int,
) -> None:
    """Delete the result of a debate, which leaves it undecided.

    `details` must have been read in the same transaction.

    Raises:
        TabbitDebateChangedError: If the debate has a different revision.
        TabbitLaterRoundDrawnError: If who won the debate has decided the teams in a
            round that is drawn.
    """
    check_revision(details, revision)
    if await _is_result_used(session, details):
        raise TabbitLaterRoundDrawnError

    await _remove_result(session, details)


async def is_result_deletable(session: AsyncSession, details: DebateDetails) -> bool:
    """Say whether a debate has a result that `delete_result` would delete."""
    return details.has_result and not await _is_result_used(session, details)


async def get_last_round_drawn_from(
    session: AsyncSession,
    details: DebateDetails,
) -> Round:
    """Get the last round that is drawn from the teams that advanced from a debate."""
    rounds = await session.scalars(
        select(models.Round)
        .join(models.BreakDebate, models.BreakDebate.round_id == models.Round.id)
        .where(_is_drawn_from(details))
        .order_by(models.Round.sequence.desc())
        .distinct()
        .limit(1),
    )
    return rounds.one().to_schema()


async def _is_result_used(session: AsyncSession, details: DebateDetails) -> bool:
    match details.round.kind:
        case RoundKind.PRELIMINARY:
            return await is_any_round_drawn(
                session,
                details.round.tournament_id,
                RoundKind.ELIMINATION,
            )
        case RoundKind.ELIMINATION:
            return len(await _list_teams_drawn_later(session, details)) > 0
        case _:  # pragma: no cover
            assert_never(details.round.kind)


async def _remove_result(session: AsyncSession, details: DebateDetails) -> None:
    await session.execute(
        delete(models.DebateResult).where(models.DebateResult.debate_id == details.id),
    )
    await record_change(session, details.id)


async def _check_later_rounds(
    session: AsyncSession,
    details: DebateDetails,
    advancing_ids: Iterable[int],
) -> None:
    """Check that the teams that advance are in any later round that is drawn."""
    drawn_later = await _list_teams_drawn_later(session, details)
    if len(drawn_later) > 0 and not drawn_later.issuperset(advancing_ids):
        raise TabbitLaterRoundDrawnError


async def _list_teams_drawn_later(
    session: AsyncSession,
    details: DebateDetails,
) -> set[int]:
    """List the teams in the debates drawn from those that advanced from a debate."""
    rows = await session.scalars(
        select(models.DebateTeam.team_id)
        .join(
            models.BreakDebate,
            models.BreakDebate.debate_id == models.DebateTeam.debate_id,
        )
        .join(models.Round, models.Round.id == models.BreakDebate.round_id)
        .where(_is_drawn_from(details)),
    )
    return set(rows)


def _is_drawn_from(details: DebateDetails) -> ColumnElement[bool]:
    """Match the later debates of a debate's break category, if it has one."""
    category_id = (
        select(models.BreakDebate.break_category_id)
        .where(models.BreakDebate.debate_id == details.id)
        .scalar_subquery()
    )
    return and_(
        models.BreakDebate.break_category_id == category_id,
        models.Round.sequence > details.round.sequence,
    )
