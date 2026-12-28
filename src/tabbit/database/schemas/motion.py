from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class MotionCreate:
    round_id: int
    text: str
    infoslide: str | None


@final
@dataclass(frozen=True, slots=True)
class Motion:
    id: int
    round_id: int
    text: str
    infoslide: str | None


@final
@dataclass(frozen=True, slots=True)
class MotionPatch:
    text: str | Unset = Unset
    infoslide: str | Unset | None = Unset


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ListMotionsQuery:
    tournament_id: int
    round_id: int | None
