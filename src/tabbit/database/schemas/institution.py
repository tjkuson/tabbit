"""Institution database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class InstitutionCreate:
    """Schema for creating an institution."""

    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class Institution:
    """Schema for an institution with ID."""

    id: int
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class InstitutionPatch:
    """Schema for partially updating an institution."""

    name: str | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListInstitutionsQuery:
    """Schema for listing institutions with filters."""

    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None
