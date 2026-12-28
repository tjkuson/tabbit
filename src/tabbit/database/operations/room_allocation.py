from collections.abc import Collection
from collections.abc import Mapping

from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.debate import list_debate_statuses
from tabbit.database.operations.room import list_rooms
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.room import RoomAvailability
from tabbit.debating.debates import DebateId
from tabbit.debating.rooms import PlacedDebate
from tabbit.debating.rooms import RoomAllocation


async def list_room_availability(
    session: AsyncSession,
    round_id: int,
) -> list[RoomAvailability]:
    """List the tournament's rooms in the order that they are used, for one round."""
    round_model = await session.get_one(models.Round, round_id)
    unavailable_ids = await session.scalars(
        select(models.UnavailableRoom.room_id).where(
            models.UnavailableRoom.round_id == round_id,
        ),
    )
    unavailable = set(unavailable_ids)
    all_rooms = await list_rooms(session, round_model.tournament_id)
    return [
        RoomAvailability(room=room, is_available=room.id not in unavailable)
        for room in all_rooms
    ]


async def list_room_absences(
    session: AsyncSession,
    tournament_id: int,
) -> set[tuple[int, int]]:
    """List the round ID and room ID of every round that cannot use a room."""
    rows = await session.execute(
        select(models.UnavailableRoom.round_id, models.UnavailableRoom.room_id).where(
            models.UnavailableRoom.tournament_id == tournament_id,
        ),
    )
    return {(round_id, room_id) for round_id, room_id in rows}


async def change_room_availability(
    session: AsyncSession,
    round_ids: Collection[int],
    changes: Mapping[int, bool],
) -> None:
    """Make rooms available or unavailable for rounds, moving debates if needed.

    If any of the rounds cannot change, none of them do. `changes` says whether each
    room that changes is to be available, by room ID.

    Raises:
        TabbitRoundFinishedError: If every debate in a round has been held.
        TabbitRoomShortageError: If a debate would be left without a room.
    """
    async with session.begin_nested():
        for round_id in round_ids:
            await _change_round(session, round_id, changes)


async def _change_round(
    session: AsyncSession,
    round_id: int,
    changes: Mapping[int, bool],
) -> None:
    availability = await list_room_availability(session, round_id)
    available = []
    unavailable = []
    for entry in availability:
        if changes.get(entry.room.id, entry.is_available):
            available.append(entry.room.id)
        else:
            unavailable.append(entry.room.id)

    debates = await _list_placed_debates(session, round_id)
    allocation = RoomAllocation(available=available, debates=debates)
    allocation.check_unfinished()
    used_until_now = [entry.room.id for entry in availability if entry.is_available]
    new_rooms = allocation.replace_lost_rooms(
        [
            debate_id
            for debate_id, debate in debates.items()
            if debate.room_id in used_until_now
        ],
    )
    round_model = await session.get_one(models.Round, round_id)
    await _put_in_rooms(session, round_model, new_rooms)

    await session.execute(
        delete(models.UnavailableRoom).where(
            models.UnavailableRoom.round_id == round_id,
        ),
    )
    session.add_all(
        models.UnavailableRoom(
            round_id=round_id,
            room_id=room_id,
            tournament_id=round_model.tournament_id,
        )
        for room_id in unavailable
    )
    await session.flush()


async def replace_lost_rooms(
    session: AsyncSession,
    round_id: int,
    debate_ids: Collection[int],
) -> None:
    """Move the debates that are still to be held in rooms that are not available.

    Raises:
        TabbitRoomShortageError: If there are too few other rooms for them.
    """
    allocation = await _load_allocation(session, round_id)
    round_model = await session.get_one(models.Round, round_id)
    new_rooms = allocation.replace_lost_rooms(
        [DebateId(debate_id) for debate_id in debate_ids],
    )
    await _put_in_rooms(session, round_model, new_rooms)


async def list_debates_without_rooms(
    session: AsyncSession,
    round_id: int,
) -> list[DebateId]:
    allocation = await _load_allocation(session, round_id)
    return allocation.list_debates_without_rooms()


async def list_spare_rooms(session: AsyncSession, round_id: int) -> list[Room]:
    allocation = await _load_allocation(session, round_id)
    spare_ids = allocation.spare_rooms()
    availability = await list_room_availability(session, round_id)
    return [entry.room for entry in availability if entry.room.id in spare_ids]


async def list_swaps(
    session: AsyncSession,
    round_id: int,
    debate_id: DebateId,
) -> list[DebateId]:
    allocation = await _load_allocation(session, round_id)
    return allocation.list_swaps(debate_id)


async def move_debates(
    session: AsyncSession,
    round_id: int,
    new_rooms: Mapping[DebateId, int],
) -> None:
    """Move debates to their new rooms, all at the same time.

    `new_rooms` has the ID of the room that each debate moves to, by debate ID.

    Raises:
        TabbitOtherDrawError: If one of the debates is not in the round.
        TabbitDebateHeldError: If one of the debates has a result.
        TabbitRoomUnavailableError: If the round cannot use one of the rooms.
        TabbitRoomTakenError: If two debates would be in the same room.
    """
    allocation = await _load_allocation(session, round_id)
    allocation.check_moves(new_rooms)

    round_model = await session.get_one(models.Round, round_id)
    await _put_in_rooms(session, round_model, new_rooms)


async def _load_allocation(session: AsyncSession, round_id: int) -> RoomAllocation:
    availability = await list_room_availability(session, round_id)
    return RoomAllocation(
        available=[entry.room.id for entry in availability if entry.is_available],
        debates=await _list_placed_debates(session, round_id),
    )


async def _list_placed_debates(
    session: AsyncSession,
    round_id: int,
) -> dict[DebateId, PlacedDebate]:
    statuses = await list_debate_statuses(session, round_id)
    rows = await session.execute(
        select(models.DebateRoom.debate_id, models.DebateRoom.room_id)
        .where(models.DebateRoom.round_id == round_id)
        .order_by(models.DebateRoom.debate_id),
    )
    rooms = {DebateId(debate_id): room_id for debate_id, room_id in rows}
    return {
        debate_id: PlacedDebate(room_id, statuses[debate_id])
        for debate_id, room_id in rooms.items()
    }


async def _put_in_rooms(
    session: AsyncSession,
    round_model: models.Round,
    new_rooms: Mapping[DebateId, int],
) -> None:
    await session.execute(
        delete(models.DebateRoom).where(models.DebateRoom.debate_id.in_(new_rooms)),
    )
    session.add_all(
        models.DebateRoom(
            debate_id=debate_id,
            round_id=round_model.id,
            tournament_id=round_model.tournament_id,
            room_id=room_id,
        )
        for debate_id, room_id in new_rooms.items()
    )
    await session.flush()
