import enum
import itertools
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import final

from tabbit.debating.formats.british_parliamentary._power_pairing.history import History


@final
@dataclass(frozen=True, slots=True)
class RankedBracket[Team]:
    """A bracket as the ranking leaves it, before the tied teams are chosen.

    `tied` has the teams on the bracket's points that are tied for the places left
    in the bracket above, and `places_above` is how many of those places there
    are. The bracket's other teams are `settled`.
    """

    points: int
    debates: int
    settled: Sequence[Team]
    tied: Sequence[Team]
    places_above: int

    @classmethod
    def of[Position: enum.Enum](
        cls,
        debate_size: int,
        histories: Mapping[Team, History[Position]],
    ) -> list[Self]:
        """Put the teams into brackets by their ranking, from the top."""

        def rank(team: Team) -> tuple[int, int]:
            return (-histories[team].team_points, histories[team].pull_ups)

        ranking = sorted(histories, key=rank)
        levels = [list(teams) for _, teams in itertools.groupby(ranking, key=rank)]

        debates: dict[int, int] = {}
        bracket_points: dict[Team, int] = {}
        for debate in itertools.batched(ranking, debate_size, strict=True):
            points = histories[debate[0]].team_points
            debates[points] = debates.get(points, 0) + 1
            bracket_points |= dict.fromkeys(debate, points)

        settled: dict[int, list[Team]] = {points: [] for points in debates}
        tied: dict[int, list[Team]] = {points: [] for points in debates}
        places_above = dict.fromkeys(debates, 0)
        for teams in levels:
            lowest = min(bracket_points[team] for team in teams)
            above = [team for team in teams if bracket_points[team] > lowest]
            if len(above) == 0:
                settled[lowest].extend(teams)
            else:
                tied[lowest].extend(teams)
                places_above[lowest] = len(above)
        return [
            cls(
                points=points,
                debates=count,
                settled=settled[points],
                tied=tied[points],
                places_above=places_above[points],
            )
            for points, count in debates.items()
        ]
