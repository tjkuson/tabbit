import collections
import enum
import itertools
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating._transport import tight_sinks
from tabbit.debating.formats.british_parliamentary._power_pairing._ranking import (
    RankedBracket,
)
from tabbit.debating.formats.british_parliamentary._power_pairing.history import History


def allowed_places[Team, Position: enum.Enum](
    positions: type[Position],
    brackets: Sequence[RankedBracket[Team]],
    histories: Mapping[Team, History[Position]],
) -> dict[Team, frozenset[Place[Position]]]:
    """Find the places that a most even draw allows each team.

    A draw is most even if and only if every team has one of its places.
    """
    could_be_in: dict[Team, frozenset[int]] = {}
    for bracket in brackets:
        could_be_in |= dict.fromkeys(bracket.settled, frozenset({bracket.points}))
    for above, bracket in itertools.pairwise(brackets):
        either = frozenset({above.points, bracket.points})
        could_be_in |= dict.fromkeys(bracket.tied, either)
    cost_groups = {
        team: CostGroup(team_brackets, histories[team].costs(positions))
        for team, team_brackets in could_be_in.items()
    }

    supplies = collections.Counter(cost_groups.values())
    demands = {
        Place(bracket.points, position): bracket.debates
        for bracket in brackets
        for position in positions
    }
    tight = tight_sinks(
        supplies,
        demands,
        costs={group: group.place_costs() for group in supplies},
    )
    return {team: tight[group] for team, group in cost_groups.items()}


@final
@dataclass(frozen=True, slots=True)
class Place[Position: enum.Enum]:
    """A position in a bracket, of which each of the bracket's debates has one."""

    bracket_points: int
    position: Position


@final
@dataclass(frozen=True, slots=True)
class CostGroup[Position: enum.Enum]:
    """Teams with the same costs in the same brackets, which a draw cannot tell apart.

    `brackets` has the points of the brackets that the teams could be drawn in.
    """

    brackets: frozenset[int]
    costs: frozendict[Position, int]

    def place_costs(self) -> dict[Place[Position], int]:
        return {
            Place(bracket, position): cost
            for bracket in self.brackets
            for position, cost in self.costs.items()
        }
