"""Round database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.debating.british_parliamentary import Progress
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class RoundCreate:
    """Schema for creating a round."""

    tournament_id: int
    sequence: int
    name: str
    abbreviation: str | None


@final
@dataclass(frozen=True, slots=True)
class Round:
    """Schema for a round with ID."""

    id: int
    tournament_id: int
    sequence: int
    name: str
    abbreviation: str | None


@final
@dataclass(frozen=True, slots=True)
class RoundDetails:
    """Schema for a round with its progress."""

    id: int
    tournament_id: int
    sequence: int
    name: str
    abbreviation: str | None
    progress: Progress


@final
@dataclass(frozen=True, slots=True)
class AvailableCounts:
    """Schema for how many teams, judges, and rooms are available for a round.

    The chairs are the judges who can chair a debate.
    """

    teams: int
    judges: int
    chairs: int
    rooms: int


@final
@dataclass(frozen=True, slots=True)
class RoundPatch:
    """Schema for partially updating a round."""

    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset
    sequence: int | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListRoundsQuery:
    """Schema for listing rounds with filters."""

    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None
