from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TagCreate:
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class Tag:
    id: int
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class TagPatch:
    name: str | Unset = Unset
