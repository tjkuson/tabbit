"""The rules of British Parliamentary debating."""

import enum
import itertools
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.exceptions import TabbitDebateError
from tabbit.exceptions import TabbitTeamCountError


@final
class DebatePosition(enum.StrEnum):
    OPENING_GOVERNMENT = "opening_government"
    OPENING_OPPOSITION = "opening_opposition"
    CLOSING_GOVERNMENT = "closing_government"
    CLOSING_OPPOSITION = "closing_opposition"


@final
@dataclass(frozen=True, slots=True)
class Debate:
    """The team in each position."""

    team_ids: frozendict[DebatePosition, int]

    def __post_init__(self) -> None:
        if self.team_ids.keys() != set(DebatePosition):
            raise TabbitDebateError("A debate must have a team in every position.")

        if len(set(self.team_ids.values())) != len(self.team_ids):
            raise TabbitDebateError("A team cannot have two positions in a debate.")


def draw_at_random(team_ids: Sequence[int]) -> list[Debate]:
    """Put every team into a debate, with random opponents and positions.

    Raises:
        TabbitTeamCountError: If there are no teams, or some debates would be short
            of teams.
    """
    if len(team_ids) == 0 or len(team_ids) % len(DebatePosition) != 0:
        raise TabbitTeamCountError(len(team_ids))

    shuffled = random.sample(team_ids, k=len(team_ids))
    return [
        Debate(team_ids=frozendict(zip(DebatePosition, debate, strict=True)))
        for debate in itertools.batched(shuffled, len(DebatePosition), strict=True)
    ]
