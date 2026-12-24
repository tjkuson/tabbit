from dataclasses import dataclass
from typing import final

from tabbit.debating.judges import ConflictLevel
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class ConflictKindCreate:
    tournament_id: int
    name: str
    level: ConflictLevel


@final
@dataclass(frozen=True, slots=True)
class ConflictKind:
    id: int
    tournament_id: int
    name: str
    level: ConflictLevel


@final
@dataclass(frozen=True, slots=True)
class ConflictKindPatch:
    name: str | Unset = Unset
    level: ConflictLevel | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListConflictKindsQuery:
    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None
