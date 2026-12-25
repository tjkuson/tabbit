import asyncio
import secrets
from typing import assert_never
from typing import final

from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.breaks import plan_round
from tabbit.database.operations.room_allocation import list_room_availability
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import is_any_preliminary_round_unfinished
from tabbit.database.operations.round import is_round_drawn
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.debate import Debate
from tabbit.debating import british_parliamentary
from tabbit.debating.elimination import list_undrawn_debates
from tabbit.debating.rooms import give_out_rooms
from tabbit.debating.rooms import take_first_rooms
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError


@final
class TabbitRoundHasBallotsError(TabbitError):
    pass


@final
class TabbitRoundHasJudgesError(TabbitError):
    pass


async def create_draw(
    session: AsyncSession,
    round_id: int,
) -> list[Debate] | None:
    """Draw a round's debates.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitRoundUnfinishedError: If the round is preliminary, and an earlier
            round has not been drawn or is missing a ballot.
        TabbitPreliminaryRoundUnfinishedError: If the round is an elimination round,
            and a preliminary round has not been drawn or is missing a ballot.
        TabbitRoundWithoutCategoryError: If the round is an elimination round that
            no category has.
        TabbitBreakRoundNotReadyError: If a category that has the round cannot be
            drawn yet.
        TabbitTeamInMultipleDebatesError: If a team would debate for more than one
            category.
        TabbitTeamCountError: If the round is preliminary, and it would have no
            teams or some debates would be short of teams.
        TabbitRoomShortageError: If there are fewer available rooms than debates.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None
    if await is_round_drawn(session, round_model.id):
        raise TabbitRoundDrawnError(f"Round {round_model.id} already has debates.")

    match round_model.kind:
        case RoundKind.PRELIMINARY:
            debate_models = await _draw_preliminary_round(session, round_model)
        case RoundKind.ELIMINATION:
            debate_models = await _draw_elimination_round(session, round_model)
        case _:  # pragma: no cover
            assert_never(round_model.kind)
    session.add_all(debate_models)
    await session.flush()
    return [debate_model.to_schema() for debate_model in debate_models]


async def _draw_preliminary_round(
    session: AsyncSession,
    round_model: models.Round,
) -> list[models.Debate]:
    every_history = await _histories(session, round_model)
    teams = await list_team_availability(session, round_model.id)
    histories = {
        entry.team.id: every_history[entry.team.id]
        for entry in teams
        if entry.is_available
    }
    room_ids = give_out_rooms(
        british_parliamentary.Turnout(len(histories)).full_debates,
        await _list_available_rooms(session, round_model.id),
        secrets.SystemRandom(),
    )
    debates = await asyncio.to_thread(
        british_parliamentary.draw,
        histories,
        secrets.randbelow,
    )
    return [
        models.Debate.from_domain(round_model, debate, room_id)
        for debate, room_id in zip(debates, room_ids, strict=True)
    ]


async def _draw_elimination_round(
    session: AsyncSession,
    round_model: models.Round,
) -> list[models.Debate]:
    if await is_any_preliminary_round_unfinished(session, round_model.tournament_id):
        raise TabbitPreliminaryRoundUnfinishedError

    planned = await plan_round(session, round_model.id)
    plans = {entry.category.id: entry.plan for entry in planned}
    to_draw = list_undrawn_debates(plans)
    available_rooms = await _list_available_rooms(session, round_model.id)
    room_ids = take_first_rooms(len(to_draw), available_rooms)
    rng = secrets.SystemRandom()
    return [
        models.Debate.from_break(
            round_model,
            debate.category_id,
            debate.number,
            british_parliamentary.UndecidedEliminationDebate(
                seating=british_parliamentary.Seating.by_lot(debate.team_ids, rng),
                advancing_count=debate.advancing_count,
            ),
            room_id,
        )
        for debate, room_id in zip(to_draw, room_ids, strict=True)
    ]


async def _list_available_rooms(session: AsyncSession, round_id: int) -> list[int]:
    availability = await list_room_availability(session, round_id)
    return [entry.room.id for entry in availability if entry.is_available]


async def _histories(
    session: AsyncSession,
    round_model: models.Round,
) -> dict[int, british_parliamentary.TeamHistory]:
    team_ids = await session.scalars(
        select(models.Team.id).where(
            models.Team.tournament_id == round_model.tournament_id,
        ),
    )
    is_earlier = and_(
        models.Round.tournament_id == round_model.tournament_id,
        models.Round.kind == RoundKind.PRELIMINARY,
        models.Round.sequence < round_model.sequence,
    )
    earlier_round_ids = await session.scalars(select(models.Round.id).where(is_earlier))
    debates_by_round: dict[int, list[british_parliamentary.PreliminaryDebate]] = {
        earlier_round_id: [] for earlier_round_id in earlier_round_ids
    }
    earlier_debates = await session.scalars(
        select(models.Debate)
        .join(models.Round)
        .where(is_earlier)
        .options(
            selectinload(models.Debate.teams).selectinload(models.DebateTeam.speeches),
        ),
    )
    for debate_model in earlier_debates:
        debate = debate_model.to_preliminary()
        debates_by_round[debate_model.round_id].append(debate)

    return british_parliamentary.team_histories(
        team_ids.all(),
        debates_by_round.values(),
    )


async def delete_draw(
    session: AsyncSession,
    round_id: int,
) -> int | None:
    """Delete every debate in a round.

    Raises:
        TabbitRoundHasBallotsError: If any of the debates has a ballot.
        TabbitRoundHasJudgesError: If any of the debates has a judge on it.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None

    if await _has_ballots(session, round_id):
        raise TabbitRoundHasBallotsError(f"Round {round_id} has ballots.")
    if await _has_judges(session, round_id):
        raise TabbitRoundHasJudgesError

    await session.execute(
        delete(models.Debate).where(models.Debate.round_id == round_id),
    )
    return round_id


async def _has_ballots(session: AsyncSession, round_id: int) -> bool:
    is_any_saved = await session.scalars(
        select(
            exists().where(
                models.Debate.round_id == round_id,
                models.Debate.ballot_revision > 0,
            ),
        ),
    )
    return is_any_saved.one()


async def _has_judges(session: AsyncSession, round_id: int) -> bool:
    is_any_placed = await session.scalars(
        select(exists().where(models.DebateJudge.round_id == round_id)),
    )
    return is_any_placed.one()
