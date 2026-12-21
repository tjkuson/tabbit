import collections
from collections.abc import Sequence
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.room import ListRoomsQuery
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.room import RoomCreate
from tabbit.database.schemas.room import RoomPatch
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitRoomNameTakenError(TabbitError):
    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(f"More than one room would be called: {', '.join(names)}.")
        self.names = names


@final
class TabbitRoomOrderError(TabbitError):
    pass


@final
class TabbitRoomInDrawError(TabbitError):
    pass


async def create_room(
    session: AsyncSession,
    room_create: RoomCreate,
) -> Room:
    """Create a room, which is used after the tournament's other rooms.

    Args:
        session: The database session to use for the operation.
        room_create: The room creation data.

    Returns:
        The created room.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitRoomNameTakenError: If another room in the tournament has the name.
    """
    tournament_model = await session.get(models.Tournament, room_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_name_taken(session, room_create.tournament_id, room_create.name):
        raise TabbitRoomNameTakenError([room_create.name])

    next_free_sequence = await _next_free_sequence(session, room_create.tournament_id)
    room_model = models.Room(
        tournament_id=room_create.tournament_id,
        name=room_create.name,
        sequence=next_free_sequence,
    )
    session.add(room_model)
    await session.flush()
    return room_model.to_schema()


async def add_rooms(
    session: AsyncSession,
    tournament_id: int,
    names: Sequence[str],
) -> None:
    """Create several rooms, which are used in this order after any other rooms.

    Raises:
        TabbitRoomNameTakenError: If two rooms would have the same name.
    """
    rooms = await list_rooms_in_tournament(session, tournament_id)
    counts = collections.Counter([*(room.name for room in rooms), *names])
    repeated = [name for name, count in counts.items() if count > 1]
    if len(repeated) > 0:
        raise TabbitRoomNameTakenError(repeated)

    next_free_sequence = await _next_free_sequence(session, tournament_id)
    session.add_all(
        models.Room(tournament_id=tournament_id, name=name, sequence=sequence)
        for sequence, name in enumerate(names, start=next_free_sequence)
    )
    await session.flush()


async def get_room(
    session: AsyncSession,
    room_id: int,
) -> Room | None:
    """Get a room via its ID.

    Args:
        session: The database session to use for the operation.
        room_id: The ID of the room to retrieve.

    Returns:
        The room if found, None otherwise.
    """
    room_model = await session.get(models.Room, room_id)
    if room_model is None:
        return None
    else:
        return room_model.to_schema()


async def delete_room(
    session: AsyncSession,
    room_id: int,
) -> int | None:
    """Delete a room via its ID.

    Args:
        session: The database session to use for the operation.
        room_id: The ID of the room to delete.

    Returns:
        The room ID if deleted, None if the room was not found.

    Raises:
        TabbitRoomInDrawError: If a debate is in the room.
    """
    if await is_room_used(session, room_id):
        raise TabbitRoomInDrawError

    return await session.scalar(
        delete(models.Room).where(models.Room.id == room_id).returning(models.Room.id),
    )


async def patch_room(
    session: AsyncSession,
    room_id: int,
    room_patch: RoomPatch,
) -> Room | None:
    """Patch a room.

    Args:
        session: The database session to use for the operation.
        room_id: The ID of the room to patch.
        room_patch: The partial room data to apply.

    Returns:
        The updated room, None if no room was found with the given ID.

    Raises:
        TabbitRoomNameTakenError: If another room in the tournament has the new name.
    """
    room_model = await session.get(models.Room, room_id)
    if room_model is None:
        return None

    if room_patch.name is not Unset and room_patch.name != room_model.name:
        if await _is_name_taken(session, room_model.tournament_id, room_patch.name):
            raise TabbitRoomNameTakenError([room_patch.name])
        room_model.name = room_patch.name

    await session.flush()
    return room_model.to_schema()


async def order_rooms(
    session: AsyncSession,
    tournament_id: int,
    room_ids: Sequence[int],
) -> None:
    """Change the order in which a tournament's rooms are used.

    Raises:
        TabbitRoomOrderError: If these are not the tournament's rooms, once each.
    """
    room_models = await session.scalars(
        select(models.Room).where(models.Room.tournament_id == tournament_id),
    )
    rooms = {room_model.id: room_model for room_model in room_models}
    if sorted(room_ids) != sorted(rooms):
        raise TabbitRoomOrderError

    next_free_sequence = await _next_free_sequence(session, tournament_id)
    for sequence, room_id in enumerate(room_ids, start=next_free_sequence):
        rooms[room_id].sequence = sequence
    await session.flush()


async def list_rooms(
    session: AsyncSession,
    list_rooms_query: ListRoomsQuery,
) -> list[Room]:
    """List rooms with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_rooms_query: The query parameters.

    Returns:
        The list of rooms matching the criteria.
    """
    query = (
        select(models.Room)
        .order_by(models.Room.tournament_id, models.Room.sequence)
        .offset(list_rooms_query.offset)
        .limit(list_rooms_query.limit)
    )
    if list_rooms_query.name is not None:
        query = query.where(
            models.Room.name.icontains(list_rooms_query.name, autoescape=True),
        )
    if list_rooms_query.tournament_id is not None:
        query = query.where(
            models.Room.tournament_id == list_rooms_query.tournament_id,
        )

    room_models = await session.scalars(query)
    return [room_model.to_schema() for room_model in room_models]


async def list_rooms_in_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> list[Room]:
    """List a tournament's rooms, in the order that they are used."""
    room_models = await session.scalars(
        select(models.Room)
        .where(models.Room.tournament_id == tournament_id)
        .order_by(models.Room.sequence),
    )
    return [room_model.to_schema() for room_model in room_models]


async def is_room_used(session: AsyncSession, room_id: int) -> bool:
    """Say whether a debate is in a room."""
    is_used = await session.scalars(
        select(exists().where(models.DebateRoom.room_id == room_id)),
    )
    return is_used.one()


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    """Say whether a room in the tournament has this name."""
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Room.tournament_id == tournament_id,
                models.Room.name == name,
            ),
        ),
    )
    return is_taken.one()


async def _next_free_sequence(session: AsyncSession, tournament_id: int) -> int:
    """Get the sequence that puts a room after all of the tournament's others."""
    next_free_sequences = await session.scalars(
        select(func.coalesce(func.max(models.Room.sequence), 0) + 1).where(
            models.Room.tournament_id == tournament_id,
        ),
    )
    return next_free_sequences.one()
