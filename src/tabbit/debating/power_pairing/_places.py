import collections
import enum
import itertools
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating.power_pairing._ranking import RankedBracket
from tabbit.debating.power_pairing._transport import tight_sinks
from tabbit.debating.power_pairing.history import History


def allowed_places[Team, Position: enum.Enum](
    positions: type[Position],
    brackets: Sequence[RankedBracket[Team]],
    histories: Mapping[Team, History[Position]],
) -> dict[Team, frozenset[Place[Position]]]:
    """Find the places that a most even draw allows each team.

    This is a transportation problem. Each cost group is a source, with a unit for
    each of its teams, and each place is a sink, which needs a team for each of
    its bracket's debates.

    Returns:
        Some places for each team. A draw is most even exactly when every team
        has one of its places.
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
    """A position in a bracket, of which there is one in each of the bracket's debates.

    The bracket is given by its points.
    """

    bracket: int
    position: Position


@final
@dataclass(frozen=True, slots=True)
class CostGroup[Position: enum.Enum]:
    """Teams that a draw cannot tell apart: the same costs in the same brackets.

    `brackets` has the points of the brackets that the teams could be drawn in.
    Those are their own bracket and, for tied teams, the bracket above it.
    """

    brackets: frozenset[int]
    costs: frozendict[Position, int]

    def place_costs(self) -> dict[Place[Position], int]:
        """Give the cost of each place that one of these teams could take."""
        return {
            Place(bracket, position): cost
            for bracket in self.brackets
            for position, cost in self.costs.items()
        }
