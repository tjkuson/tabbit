"""Speaker database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class SpeakerCreate:
    """Schema for creating a speaker."""

    team_id: int
    institution_id: int | None
    name: str


@final
@dataclass(frozen=True, slots=True)
class Speaker:
    """Schema for a speaker with ID."""

    id: int
    tournament_id: int
    team_id: int
    institution_id: int | None
    name: str


@final
@dataclass(frozen=True, slots=True)
class SpeakerPatch:
    """Schema for partially updating a speaker."""

    institution_id: int | Unset | None = Unset
    name: str | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListSpeakersQuery:
    """Schema for listing speakers with filters."""

    offset: int
    limit: int
    name: str | None = None
    team_id: int | None = None
    tournament_id: int | None = None
