"""Room database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class RoomCreate:
    """Schema for creating a room."""

    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class Room:
    """Schema for a room with ID."""

    id: int
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class RoomPatch:
    """Schema for partially updating a room."""

    name: str | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListRoomsQuery:
    """Schema for listing rooms with filters."""

    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None


@final
@dataclass(frozen=True, slots=True)
class RoomAvailability:
    """Schema for whether a round can use a room."""

    room: Room
    is_available: bool
