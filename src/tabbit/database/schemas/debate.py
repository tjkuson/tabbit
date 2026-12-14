"""Debate database schemas."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import final

from tabbit.debating.british_parliamentary import DebatePosition


@final
@dataclass(frozen=True, slots=True)
class Debate:
    """Schema for a debate with ID."""

    id: int
    round_id: int
    team_ids: Mapping[DebatePosition, int]


@final
@dataclass(frozen=True, slots=True)
class ListDebatesQuery:
    """Schema for listing debates with filters."""

    offset: int = 0
    limit: int = 100
    round_id: int | None = None
