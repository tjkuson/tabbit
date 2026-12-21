"""Seating the teams of a bracket: forming debates with one team in each position."""

import collections
import enum
import math
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import final

from tabbit.debating.power_pairing._combinatorics import Ticket
from tabbit.debating.power_pairing._combinatorics import compositions
from tabbit.debating.power_pairing._combinatorics import multinomial
from tabbit.exceptions import TabbitError

type _Taken = tuple[int, ...]


@final
class TabbitTeamCountError(TabbitError):
    def __init__(self, team_count: int, teams_per_debate: int) -> None:
        super().__init__(
            f"Debates of {teams_per_debate} cannot be filled with {team_count} teams.",
        )
        self.team_count = team_count
        self.teams_per_debate = teams_per_debate


@final
@dataclass(frozen=True, slots=True)
class Seatings[Team, Position: enum.Enum]:
    """Every way to form debates from a bracket's teams, each in an allowed position.

    Two seatings are the same if they have the same debates, whatever order the
    debates are in.
    """

    count: int
    _positions: type[Position]
    _debates: int
    _limited: Sequence[_Limited[Team]]
    _free: Sequence[Team]
    _placings: Mapping[_Taken, int]

    @classmethod
    def of(
        cls,
        positions: type[Position],
        allowed: Mapping[Team, frozenset[Position]],
    ) -> Self:
        """Count the seatings of teams that are each allowed some of the positions.

        Which teams take which position is counted first. Teams allowed only some
        positions are given theirs one team at a time, keeping count of the ways
        to reach each number of teams in each position. Teams allowed any position
        then take the places left. Whatever positions the teams have, debates can
        be formed from them in the same number of ways.

        Raises:
            TabbitTeamCountError: If the teams do not fill a whole number of
                debates.
        """
        debates, spare = divmod(len(allowed), len(positions))
        if spare != 0:
            raise TabbitTeamCountError(len(allowed), len(positions))

        teams = collections.defaultdict[frozenset[Position], list[Team]](list)
        for team, team_positions in allowed.items():
            teams[team_positions].append(team)
        free = teams.pop(frozenset(positions), [])

        ways = {(0,) * len(positions): 1}
        limited: list[_Limited[Team]] = []
        for team_positions, group in teams.items():
            can_take = [
                number
                for number, position in enumerate(positions)
                if position in team_positions
            ]
            limited.append(_Limited(can_take, group, ways))
            for _ in group:
                ways = _add_team(ways, can_take, debates)

        placings = {
            taken: reached * multinomial(debates - count for count in taken)
            for taken, reached in ways.items()
        }
        return cls(
            count=_formations(debates, len(positions)) * sum(placings.values()),
            _positions=positions,
            _debates=debates,
            _limited=limited,
            _free=free,
            _placings=placings,
        )

    def nth(self, index: int) -> list[frozendict[Position, Team]]:
        """Return the debates of the seating that has this number.

        Positions are given in the opposite order to the count: first to the teams
        allowed any position, then to the others, taking the teams allowed the same
        positions together.

        Raises:
            IndexError: If no seating has this number.
        """
        ticket = Ticket(index, self.count)
        forming = ticket.split(_formations(self._debates, len(self._positions)))
        taken = ticket.one_of(self._placings.items())
        places_left = [self._debates - count for count in taken]
        teams_by_position = ticket.deal(self._free, places_left)
        for limited in reversed(self._limited):
            split = ticket.one_of(limited.splits(taken))
            taken = _before(taken, split)
            dealt = ticket.deal(limited.teams, split)
            for teams, joining in zip(teams_by_position, dealt, strict=True):
                teams.extend(joining)

        first, *others = teams_by_position
        ordered = [forming.order(teams) for teams in others]
        return [
            frozendict(zip(self._positions, debate, strict=True))
            for debate in zip(first, *ordered, strict=True)
        ]


@final
@dataclass(frozen=True, slots=True)
class _Limited[Team]:
    """Teams allowed the same positions, which are not all of the positions.

    The positions are given by number. `before` has the number of ways to give
    positions to the teams counted before these, for each number of teams in each
    position that they can reach. It is kept once for the teams together, because
    keeping it for each team would take far more memory in a large bracket.
    """

    can_take: Sequence[int]
    teams: Sequence[Team]
    before: Mapping[_Taken, int]

    def splits(self, taken: _Taken) -> list[tuple[_Taken, int]]:
        """List the ways to split these teams between their positions.

        Each way leaves the given number of teams in each position.

        Returns:
            Each way, as how many of these teams take each position. It comes with
            the number of ways to give positions to these teams and the teams
            counted before them.
        """
        limits = [
            count if position in self.can_take else 0
            for position, count in enumerate(taken)
        ]
        splits = []
        for split in compositions(len(self.teams), limits):
            earlier = _before(taken, split)
            if earlier in self.before:
                splits.append((split, multinomial(split) * self.before[earlier]))
        return splits


def _before(taken: _Taken, split: _Taken) -> _Taken:
    """Count the teams in each position without the teams that a split puts there."""
    return tuple(count - part for count, part in zip(taken, split, strict=True))


def _add_team(
    ways: Mapping[_Taken, int],
    can_take: Sequence[int],
    debates: int,
) -> dict[_Taken, int]:
    """Count the ways to give positions once one more team has taken one of its own."""
    added: dict[_Taken, int] = {}
    for taken, reached in ways.items():
        for position in can_take:
            if taken[position] == debates:
                continue

            after = list(taken)
            after[position] += 1
            added[tuple(after)] = added.get(tuple(after), 0) + reached
    return added


def _formations(debates: int, positions: int) -> int:
    """Count the ways to form debates from teams that have their positions.

    A debate is known by its team in the first position, so the ways differ only
    in which team of each other position joins which of those.
    """
    # typeshed gives `int ** int` as `Any`, because a negative power is a float.
    return math.factorial(debates) ** (positions - 1)  # ty: ignore[unsound-return]
