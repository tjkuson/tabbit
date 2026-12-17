"""Team database schemas."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.speaker import Speaker
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TeamCreate:
    """Schema for creating a team."""

    tournament_id: int
    name: str
    abbreviation: str | None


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
class TeamDetails:
    """Schema for a team with its speakers."""

    id: int
    tournament_id: int
    name: str
    abbreviation: str | None
    speakers: Sequence[Speaker]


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

    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None


@final
@dataclass(frozen=True, slots=True)
class TeamAvailability:
    """Schema for whether a team can debate in a round."""

    team: Team
    is_available: bool
