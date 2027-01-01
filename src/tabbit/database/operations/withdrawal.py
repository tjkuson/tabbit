from collections.abc import Set as AbstractSet
from typing import final

from sqlalchemy import ColumnElement
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy import true
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.revision import record_change
from tabbit.database.operations.room_allocation import replace_lost_rooms
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.withdrawal import Withdrawal
from tabbit.debating.formats import Format
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import DebateInRound
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitEliminationRoundError
from tabbit.exceptions import TabbitError


@final
class TabbitDebateCannotBeMissedError(TabbitError):
    pass


async def withdraw_team(
    session: AsyncSession,
    team_id: int,
    round_id: int,
) -> Withdrawal | None:
    """Record that a team withdraws, or change the first round that it misses.

    The team's debates from that round on become forfeits.

    Raises:
        TabbitRoundNotFoundError: If the round is not in the team's tournament.
        TabbitEliminationRoundError: If the round is an elimination round.
        TabbitLaterRoundDrawnError: If an elimination round has debates.
        TabbitDebateCannotBeMissedError: If the team would miss a debate that has a
            result or feedback, or that a format without forfeits has drawn.
        TabbitRoomShortageError: If the team misses fewer rounds than before, and one
            of its debates would be without a room.
    """
    team_model = await session.get(models.Team, team_id)
    if team_model is None:
        return None
    round_model = await session.get(models.Round, round_id)
    if round_model is None or round_model.tournament_id != team_model.tournament_id:
        raise TabbitRoundNotFoundError
    if round_model.kind != RoundKind.PRELIMINARY:
        raise TabbitEliminationRoundError
    if await is_any_round_drawn(
        session, team_model.tournament_id, RoundKind.ELIMINATION
    ):
        raise TabbitLaterRoundDrawnError
    possible = await list_rounds_team_can_miss(session, team_id)
    if round_id not in {round_.id for round_ in possible}:
        raise TabbitDebateCannotBeMissedError

    before = await _list_missed_debates(session, team_id)
    async with session.begin_nested():
        await session.merge(
            models.TeamWithdrawal(
                team_id=team_id,
                round_id=round_id,
                tournament_id=team_model.tournament_id,
                round_kind=round_model.kind,
            ),
        )
        await session.flush()
        await _update_debates(session, team_id, before)
    return Withdrawal(team_id=team_id, round_id=round_id)


async def list_rounds_team_can_miss(
    session: AsyncSession,
    team_id: int,
) -> list[Round]:
    """List the preliminary rounds that a team could withdraw before."""
    team_model = await session.get_one(models.Team, team_id)
    if await is_any_round_drawn(
        session, team_model.tournament_id, RoundKind.ELIMINATION
    ):
        return []

    tournament_model = await session.get_one(
        models.Tournament,
        team_model.tournament_id,
    )
    last_needed = await session.scalars(
        select(func.coalesce(func.max(models.Round.sequence), 0))
        .join(models.Debate, models.Debate.round_id == models.Round.id)
        .where(
            models.Round.kind == RoundKind.PRELIMINARY,
            models.Debate.teams.any(models.DebateTeam.team_id == team_id),
            _cannot_be_missed(tournament_model.format),
        ),
    )
    round_models = await session.scalars(
        select(models.Round)
        .where(
            models.Round.tournament_id == team_model.tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
            models.Round.sequence > last_needed.one(),
        )
        .order_by(models.Round.sequence),
    )
    return [round_model.to_schema() for round_model in round_models]


def _cannot_be_missed(format_: Format) -> ColumnElement[bool]:
    if format_.rules.has_forfeits:
        return or_(
            models.Debate.result.has(),
            exists().where(models.Feedback.debate_id == models.Debate.id),
        )
    else:
        return true()


async def get_withdrawal(session: AsyncSession, team_id: int) -> Withdrawal | None:
    withdrawal_model = await session.get(models.TeamWithdrawal, team_id)
    if withdrawal_model is None:
        return None
    return Withdrawal(team_id=team_id, round_id=withdrawal_model.round_id)


async def list_withdrawals(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, Withdrawal]:
    """Give the withdrawal of each team that has left a tournament, by team ID."""
    withdrawal_models = await session.scalars(
        select(models.TeamWithdrawal).where(
            models.TeamWithdrawal.tournament_id == tournament_id,
        ),
    )
    return {
        withdrawal_model.team_id: Withdrawal(
            team_id=withdrawal_model.team_id,
            round_id=withdrawal_model.round_id,
        )
        for withdrawal_model in withdrawal_models
    }


async def delete_withdrawal(session: AsyncSession, team_id: int) -> int | None:
    """Put a team back into its tournament.

    Raises:
        TabbitLaterRoundDrawnError: If an elimination round has debates.
        TabbitRoomShortageError: If one of its debates would be without a room.
    """
    withdrawal_model = await session.get(models.TeamWithdrawal, team_id)
    if withdrawal_model is None:
        return None
    if await is_any_round_drawn(
        session, withdrawal_model.tournament_id, RoundKind.ELIMINATION
    ):
        raise TabbitLaterRoundDrawnError

    before = await _list_missed_debates(session, team_id)
    async with session.begin_nested():
        await session.delete(withdrawal_model)
        await session.flush()
        await _update_debates(session, team_id, before)
    return team_id


async def _list_missed_debates(
    session: AsyncSession,
    team_id: int,
) -> set[DebateInRound]:
    """List the debates that a team is drawn in after it has withdrawn."""
    rows = await session.execute(
        select(models.DebateTeam.round_id, models.DebateTeam.debate_id).where(
            models.DebateTeam.team_id == team_id,
            models.DebateTeam.has_withdrawn,
        ),
    )
    return {
        DebateInRound(round_id=round_id, debate_id=DebateId(debate_id))
        for round_id, debate_id in rows
    }


async def _update_debates(
    session: AsyncSession,
    team_id: int,
    missed_before: AbstractSet[DebateInRound],
) -> None:
    """Record which debates a team has come to miss, or misses no more.

    Raises:
        TabbitRoomShortageError: If one that it misses no more would be without a room.
    """
    missed = await _list_missed_debates(session, team_id)
    for debate in missed_before ^ missed:
        await record_change(session, debate.debate_id)
    for debate in missed_before - missed:
        await replace_lost_rooms(session, debate.round_id, [debate.debate_id])
