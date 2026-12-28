from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.speaker import Speaker
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TeamKind
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TeamCreate:
    tournament_id: int
    name: str
    abbreviation: str | None
    kind: TeamKind
    seeding_group: SeedingGroup


@final
@dataclass(frozen=True, slots=True)
class Team:
    id: int
    tournament_id: int
    name: str
    abbreviation: str | None
    kind: TeamKind
    seeding_group: SeedingGroup


@final
@dataclass(frozen=True, slots=True)
class TeamDetails:
    id: int
    tournament_id: int
    name: str
    abbreviation: str | None
    kind: TeamKind
    seeding_group: SeedingGroup
    speakers: Sequence[Speaker]

    @property
    def speaker_ids(self) -> set[int]:
        return {speaker.id for speaker in self.speakers}


@final
@dataclass(frozen=True, slots=True)
class TeamPatch:
    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset
    kind: TeamKind | Unset = Unset
    seeding_group: SeedingGroup | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class TeamAvailability:
    team: Team
    is_available: bool
    has_withdrawn: bool
