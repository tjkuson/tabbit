"""Conflict kind database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.debating.judges import ConflictLevel
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class ConflictKindCreate:
    """Schema for creating a kind of conflict."""

    tournament_id: int
    name: str
    level: ConflictLevel


@final
@dataclass(frozen=True, slots=True)
class ConflictKind:
    """Schema for a kind of conflict with ID."""

    id: int
    tournament_id: int
    name: str
    level: ConflictLevel


@final
@dataclass(frozen=True, slots=True)
class ConflictKindPatch:
    """Schema for partially updating a kind of conflict."""

    name: str | Unset = Unset
    level: ConflictLevel | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListConflictKindsQuery:
    """Schema for listing kinds of conflict with filters."""

    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None
