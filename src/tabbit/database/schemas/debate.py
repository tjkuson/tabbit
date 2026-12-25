from collections.abc import Mapping
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating import british_parliamentary
from tabbit.debating.british_parliamentary import DebatePosition


@final
@dataclass(frozen=True, slots=True)
class PreliminaryDebate:
    id: int
    round_id: int
    room_id: int
    team_ids: Mapping[DebatePosition, int]


@final
@dataclass(frozen=True, slots=True)
class EliminationDebate:
    id: int
    round_id: int
    room_id: int
    team_ids: Mapping[DebatePosition, int]
    break_category_id: int
    number: int
    advancing_count: int


type Debate = PreliminaryDebate | EliminationDebate


@final
@dataclass(frozen=True, slots=True)
class DebateDetails:
    """`ballot_revision` counts how many times the ballot has changed."""

    id: int
    round: Round
    room: Room
    teams: Mapping[DebatePosition, TeamDetails]
    debate: british_parliamentary.Debate
    ballot_revision: int

    @property
    def has_ballot(self) -> bool:
        return self.ballot_revision > 0


@final
@dataclass(frozen=True, slots=True)
class ListDebatesQuery:
    offset: int
    limit: int
    round_id: int | None = None
    break_category_id: int | None = None
