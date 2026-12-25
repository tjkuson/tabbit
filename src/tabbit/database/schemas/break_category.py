from dataclasses import dataclass
from typing import final

from tabbit.debating.breaks import Eligibility
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.elimination import BreakSize
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class BreakCategoryCreate:
    tournament_id: int
    name: str
    sequence: int
    size: BreakSize
    multiple_breaks: MultipleBreaks
    eligibility: Eligibility


@final
@dataclass(frozen=True, slots=True)
class BreakCategory:
    id: int
    tournament_id: int
    name: str
    sequence: int
    size: BreakSize
    multiple_breaks: MultipleBreaks
    eligibility: Eligibility


@final
@dataclass(frozen=True, slots=True)
class BreakCategoryPatch:
    name: str | Unset = Unset
    sequence: int | Unset = Unset
    size: BreakSize | Unset = Unset
    multiple_breaks: MultipleBreaks | Unset = Unset
    eligibility: Eligibility | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListBreakCategoriesQuery:
    offset: int
    limit: int
    tournament_id: int | None = None
