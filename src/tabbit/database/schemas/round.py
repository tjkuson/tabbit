from collections.abc import Mapping
from dataclasses import dataclass
from typing import final

from tabbit.debating.formats import Format
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import Progress
from tabbit.debating.rounds import RoundKind
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class RoundCreate:
    tournament_id: int
    sequence: int
    name: str
    abbreviation: str | None
    kind: RoundKind
    adjudication: Adjudication
    preparation_choice: PreparationChoice = PreparationChoice.USUAL
    smallest_panel: int | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class Round:
    id: int
    tournament_id: int
    sequence: int
    name: str
    abbreviation: str | None
    format: Format
    kind: RoundKind
    adjudication: Adjudication
    preparation_choice: PreparationChoice
    preparation: Preparation
    smallest_panel: int


@final
@dataclass(frozen=True, slots=True)
class RoundDetails:
    id: int
    tournament_id: int
    sequence: int
    name: str
    abbreviation: str | None
    kind: RoundKind
    adjudication: Adjudication
    preparation_choice: PreparationChoice
    preparation: Preparation
    smallest_panel: int
    progress: Progress


@final
@dataclass(frozen=True, slots=True)
class AvailabilityChanges:
    """Whether each team, judge, and room that changes is to be available, by ID."""

    teams: Mapping[int, bool]
    judges: Mapping[int, bool]
    rooms: Mapping[int, bool]


@final
@dataclass(frozen=True, slots=True)
class AvailableCounts:
    """The chairs are the judges who can chair a debate."""

    teams: int
    judges: int
    chairs: int
    rooms: int


@final
@dataclass(frozen=True, slots=True)
class RoundPatch:
    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset
    sequence: int | Unset = Unset
    adjudication: Adjudication | Unset = Unset
    preparation_choice: PreparationChoice | Unset = Unset
    smallest_panel: int | Unset = Unset
