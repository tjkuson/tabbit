from dataclasses import dataclass
from typing import final

from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class SpeakerCreate:
    team_id: int
    institution_id: int | None
    name: str
    tag_ids: frozenset[int] = frozenset()


@final
@dataclass(frozen=True, slots=True)
class Speaker:
    id: int
    tournament_id: int
    team_id: int
    institution_id: int | None
    name: str
    tag_ids: frozenset[int]


@final
@dataclass(frozen=True, slots=True)
class SpeakerPatch:
    institution_id: int | Unset | None = Unset
    name: str | Unset = Unset
    tag_ids: frozenset[int] | Unset = Unset


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ListSpeakersQuery:
    tournament_id: int
    team_id: int | None
    tag_id: int | None
