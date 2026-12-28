from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating.breaks import Eligibility
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.elimination import Bracket
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class BreakCategoryCreate:
    tournament_id: int
    name: str
    sequence: int
    size: int
    multiple_breaks: MultipleBreaks
    eligibility: Eligibility
    round_ids: frozenset[int] = frozenset()
    excluded_team_ids: frozenset[int] = frozenset()


@final
@dataclass(frozen=True, slots=True)
class BreakCategory:
    id: int
    tournament_id: int
    name: str
    sequence: int
    bracket: Bracket
    multiple_breaks: MultipleBreaks
    eligibility: Eligibility
    round_ids: Sequence[int]
    excluded_team_ids: frozenset[int]


@final
@dataclass(frozen=True, slots=True)
class BreakCategoryPatch:
    name: str | Unset = Unset
    sequence: int | Unset = Unset
    size: int | Unset = Unset
    multiple_breaks: MultipleBreaks | Unset = Unset
    eligibility: Eligibility | Unset = Unset
    round_ids: frozenset[int] | Unset = Unset
    excluded_team_ids: frozenset[int] | Unset = Unset
