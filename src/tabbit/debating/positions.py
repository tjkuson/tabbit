import enum
import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import final

from tabbit.exceptions import TabbitError


@final
class TabbitDebateError(TabbitError, ValueError):
    pass


@final
class TabbitTeamNotInDebateError(TabbitError):
    pass


@final
class TabbitPositionsNotInFormatError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True)
class TeamPositions[Position: enum.Enum]:
    kind: type[Position]
    team_ids: frozendict[Position, int]

    def __post_init__(self) -> None:
        if self.team_ids.keys() != set(self.kind):
            raise TabbitDebateError("A debate must have a team in every position.")

        if len(set(self.team_ids.values())) != len(self.team_ids):
            raise TabbitDebateError("A team cannot have two positions in a debate.")

    @classmethod
    def in_order(cls, kind: type[Position], team_ids: Sequence[int]) -> Self:
        return cls(kind, frozendict(zip(kind, team_ids, strict=True)))

    @classmethod
    def by_lot(
        cls,
        kind: type[Position],
        team_ids: Sequence[int],
        rng: random.Random,
    ) -> Self:
        return cls.in_order(kind, rng.sample(team_ids, len(team_ids)))

    def with_teams(self, team_ids: Sequence[int]) -> Self:
        """Put other teams in these positions, in order."""
        return self.in_order(self.kind, team_ids)

    @property
    def lowest_team_id(self) -> int:
        return min(self.team_ids.values())

    def pulled_up(self, points: Mapping[int, int]) -> list[int]:
        """List the teams that had fewer points before the debate than another in it."""
        bracket = max(points[team_id] for team_id in self.team_ids.values())
        return [
            team_id for team_id in self.team_ids.values() if points[team_id] < bracket
        ]

    def by_team[T](self, by_position: Mapping[Position, T]) -> dict[int, T]:
        """Give each team, by its ID, what its position has."""
        return {
            team_id: by_position[position]
            for position, team_id in self.team_ids.items()
        }

    def check_teams(self, team_ids: Collection[int]) -> None:
        """Check that teams are in the debate.

        Raises:
            TabbitTeamNotInDebateError: If one of them is not.
        """
        if not set(self.team_ids.values()).issuperset(team_ids):
            raise TabbitTeamNotInDebateError


@final
class BracketPlace(enum.Enum):
    """What the draw gives teams if a toss will decide their sides.

    The higher place is the better seed's, whoever has won it since.
    """

    HIGHER_PLACE = "higher_place"
    LOWER_PLACE = "lower_place"


def positions_after_toss[Side: enum.Enum](
    places: TeamPositions[BracketPlace],
    sides: type[Side],
    first_team_id: int,
) -> TeamPositions[Side]:
    """Give the teams of a debate their sides, now that a toss has decided them.

    Raises:
        TabbitTeamNotInDebateError: If the team that speaks first is not in the debate.
    """
    places.check_teams([first_team_id])
    others = [
        team_id for team_id in places.team_ids.values() if team_id != first_team_id
    ]
    return TeamPositions.in_order(sides, [first_team_id, *others])
