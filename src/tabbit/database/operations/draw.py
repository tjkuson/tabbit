import asyncio
import secrets
from collections.abc import Mapping
from typing import final

from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.room_allocation import list_room_availability
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import is_round_drawn
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.debate import Debate
from tabbit.debating import british_parliamentary
from tabbit.debating.rooms import give_out_rooms
from tabbit.debating.rounds import TabbitOtherDrawError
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
    """Draw every available team into debates, using earlier results.

    The draw is worked out in another thread, so that the event loop is not held
    up.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to draw.

    Returns:
        The debates in the draw, None if the round was not found.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitRoundUnfinishedError: If an earlier round has not been drawn, or is
            missing a ballot.
        TabbitTeamCountError: If no teams are available, or some debates would be
            short of teams.
        TabbitRoomShortageError: If there are fewer available rooms than debates.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None

    every_history = await _histories(session, round_model)
    teams = await list_team_availability(session, round_id)
    histories = {
        entry.team.id: every_history[entry.team.id]
        for entry in teams
        if entry.is_available
    }
    availability = await list_room_availability(session, round_id)
    rooms = {entry.room.id: entry.room for entry in availability if entry.is_available}
    room_ids = give_out_rooms(
        british_parliamentary.Turnout(len(histories)).full_debates,
        list(rooms),
        secrets.SystemRandom(),
    )
    debates = await asyncio.to_thread(
        british_parliamentary.draw,
        histories,
        secrets.randbelow,
    )
    debate_models = [
        models.Debate.from_domain(round_model, debate, rooms[room_id])
        for debate, room_id in zip(debates, room_ids, strict=True)
    ]
    session.add_all(debate_models)
    await session.flush()
    return [debate_model.to_schema() for debate_model in debate_models]


async def _histories(
    session: AsyncSession,
    round_model: models.Round,
) -> dict[int, british_parliamentary.TeamHistory]:
    """Work out each team's history before a round that has not been drawn.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitRoundUnfinishedError: If an earlier round has not been drawn, or is
            missing a ballot.
    """
    if await is_round_drawn(session, round_model.id):
        raise TabbitRoundDrawnError(f"Round {round_model.id} already has debates.")

    team_ids = await session.scalars(
        select(models.Team.id).where(
            models.Team.tournament_id == round_model.tournament_id,
        ),
    )
    is_earlier = and_(
        models.Round.tournament_id == round_model.tournament_id,
        models.Round.sequence < round_model.sequence,
    )
    earlier_round_ids = await session.scalars(select(models.Round.id).where(is_earlier))
    debates_by_round: dict[int, list[british_parliamentary.Debate]] = {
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
        debates_by_round[debate_model.round_id].append(debate_model.to_domain())

    return british_parliamentary.team_histories(
        team_ids.all(),
        debates_by_round.values(),
    )


async def set_announced_rooms(
    session: AsyncSession,
    round_id: int,
    room_names: Mapping[int, str],
) -> None:
    """Record the room that has been announced for each debate in a round.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round.
        room_names: The names of the rooms that were announced, by debate ID.

    Raises:
        TabbitOtherDrawError: If these are not the debates in the round.
    """
    debate_models = await session.scalars(
        select(models.Debate).where(models.Debate.round_id == round_id),
    )
    debates = {debate_model.id: debate_model for debate_model in debate_models}
    if debates.keys() != room_names.keys():
        raise TabbitOtherDrawError

    for debate_id, debate_model in debates.items():
        debate_model.announced_room_name = room_names[debate_id]
    await session.flush()


async def delete_draw(
    session: AsyncSession,
    round_id: int,
) -> int | None:
    """Delete every debate in a round.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round.

    Returns:
        The round ID if deleted, None if the round was not found.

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
    """Say whether any of a round's debates has a ballot."""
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
    """Say whether any of a round's debates has a judge on it."""
    is_any_placed = await session.scalars(
        select(exists().where(models.DebateJudge.round_id == round_id)),
    )
    return is_any_placed.one()
