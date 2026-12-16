import enum
from dataclasses import dataclass
from typing import final


@final
@dataclass(frozen=True, slots=True)
class History[Position: enum.Enum]:
    """What a team has done in the rounds before the one being drawn.

    `positions` has the number of debates that the team has had in each position.
    A position that the team has not had can be left out.
    """

    team_points: int = 0
    pull_ups: int = 0
    positions: frozendict[Position, int] = frozendict()

    def costs(self, positions: type[Position]) -> frozendict[Position, int]:
        """Give what each position would cost the team in its next debate.

        The cost is set out under "Evenness" in `docs/reference/draws.md`, where a
        debate has four positions.
        """
        costs = {}
        for position in positions:
            counts = {other: self.positions.get(other, 0) for other in positions}
            counts[position] += 1
            debates = sum(counts.values())
            differences = [len(counts) * count - debates for count in counts.values()]
            costs[position] = sum(difference**2 for difference in differences) ** 2
        return frozendict(costs)
