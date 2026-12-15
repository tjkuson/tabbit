"""Team database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TeamCreate:
    """Schema for creating a team."""

    tournament_id: int
    name: str
    abbreviation: str | None = None


@final
@dataclass(frozen=True, slots=True)
class Team:
    """Schema for a team with ID."""

    id: int
    tournament_id: int
    name: str
    abbreviation: str | None


@final
@dataclass(frozen=True, slots=True)
class TeamPatch:
    """Schema for partially updating a team."""

    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset


@final
@dataclass(frozen=True, slots=True)
class ListTeamsQuery:
    """Schema for listing teams with filters."""

    offset: int = 0
    limit: int = 100
    name: str | None = None
    tournament_id: int | None = None
