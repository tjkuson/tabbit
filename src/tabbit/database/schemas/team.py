from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.speaker import Speaker
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TeamCreate:
    tournament_id: int
    name: str
    abbreviation: str | None


@final
@dataclass(frozen=True, slots=True)
class Team:
    id: int
    tournament_id: int
    name: str
    abbreviation: str | None


@final
@dataclass(frozen=True, slots=True)
class TeamDetails:
    id: int
    tournament_id: int
    name: str
    abbreviation: str | None
    speakers: Sequence[Speaker]


@final
@dataclass(frozen=True, slots=True)
class TeamPatch:
    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset


@final
@dataclass(frozen=True, slots=True)
class ListTeamsQuery:
    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None


@final
@dataclass(frozen=True, slots=True)
class TeamAvailability:
    team: Team
    is_available: bool
