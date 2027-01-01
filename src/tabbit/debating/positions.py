import enum
import random
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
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


class OpposedSide(enum.Enum):
    """One of the two sides of a debate between two teams."""

    @property
    def other(self) -> Self:
        [other] = [side for side in type(self) if side is not self]
        return other


@final
@dataclass(frozen=True, slots=True)
class ByPosition[Position: enum.Enum, T]:
    """Whatever each position in a debate has one of, such as its marks."""

    kind: type[Position]
    values: frozendict[Position, T]

    def __post_init__(self) -> None:
        if self.values.keys() != set(self.kind):
            raise TabbitDebateError("Every position in a debate must have one.")

    @classmethod
    def in_order(cls, kind: type[Position], values: Iterable[T]) -> Self:
        return cls(kind, frozendict(zip(kind, values, strict=True)))

    def of(self, position: Position) -> T:
        return self.values[position]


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

    def pulled_up(self, brackets: Mapping[int, int | Fraction]) -> list[int]:
        """List the teams that came to the debate from a lower bracket than another."""
        highest = max(brackets[team_id] for team_id in self.team_ids.values())
        return [
            team_id for team_id in self.team_ids.values() if brackets[team_id] < highest
        ]

    def by_team[T](self, by_position: Mapping[Position, T]) -> dict[int, T]:
        """Give each team, by its ID, what its position has."""
        return {
            team_id: by_position[position]
            for position, team_id in self.team_ids.items()
        }

    def opponent_ids(self, team_id: int) -> list[int]:
        return [other for other in self.team_ids.values() if other != team_id]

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


def positions_after_toss[Side: OpposedSide](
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
