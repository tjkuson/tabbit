"""Motion database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class MotionCreate:
    """Schema for creating a motion."""

    round_id: int
    text: str
    infoslide: str | None = None


@final
@dataclass(frozen=True, slots=True)
class Motion:
    """Schema for a motion with ID."""

    id: int
    round_id: int
    text: str
    infoslide: str | None


@final
@dataclass(frozen=True, slots=True)
class MotionPatch:
    """Schema for partially updating a motion."""

    text: str | Unset = Unset
    infoslide: str | Unset | None = Unset


@final
@dataclass(frozen=True, slots=True)
class ListMotionsQuery:
    """Schema for listing motions with filters."""

    offset: int = 0
    limit: int = 100
    round_id: int | None = None
    text: str | None = None
