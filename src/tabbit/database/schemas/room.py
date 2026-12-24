from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class RoomCreate:
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class Room:
    id: int
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class RoomPatch:
    name: str | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListRoomsQuery:
    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None


@final
@dataclass(frozen=True, slots=True)
class RoomAvailability:
    room: Room
    is_available: bool
