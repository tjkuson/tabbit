"""Debate database schemas."""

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
class Debate:
    """Schema for a debate with ID."""

    id: int
    round_id: int
    room_id: int
    expected_room_name: str
    team_ids: Mapping[DebatePosition, int]


@final
@dataclass(frozen=True, slots=True)
class DebateDetails:
    """Schema for a debate with its round, room, teams, and any ballot.

    `expected_room_name` is the room that its teams expect it to be in: the one it
    was drawn in, or the one that they have been told since. `ballot_revision`
    counts how many times the ballot has been saved.
    """

    id: int
    round: Round
    room: Room
    expected_room_name: str
    teams: Mapping[DebatePosition, TeamDetails]
    debate: british_parliamentary.Debate
    ballot_revision: int

    @property
    def has_ballot(self) -> bool:
        return isinstance(self.debate, british_parliamentary.DecidedDebate)

    @property
    def has_moved(self) -> bool:
        """Whether the debate is still to be held, and not where its teams expect."""
        return not self.has_ballot and self.expected_room_name != self.room.name


@final
@dataclass(frozen=True, slots=True)
class ListDebatesQuery:
    """Schema for listing debates with filters."""

    offset: int
    limit: int
    round_id: int | None = None
