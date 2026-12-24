from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class InstitutionCreate:
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class Institution:
    id: int
    tournament_id: int
    name: str


@final
@dataclass(frozen=True, slots=True)
class InstitutionPatch:
    name: str | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListInstitutionsQuery:
    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None
