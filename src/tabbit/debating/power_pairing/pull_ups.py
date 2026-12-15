"""Choosing which tied teams are pulled up, so that a most even draw can follow.

The rules are set out in `docs/reference/draws.md`. Every choice that allows a
most even draw is counted, so that a number picked at random below the count gives
each of them the same chance.
"""

import collections
import enum
import itertools
import math
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import final

from tabbit.debating.power_pairing._combinatorics import Ticket
from tabbit.debating.power_pairing._combinatorics import compositions
from tabbit.debating.power_pairing._places import Place
from tabbit.debating.power_pairing._places import allowed_places
from tabbit.debating.power_pairing._ranking import RankedBracket
from tabbit.debating.power_pairing.history import History


@final
@dataclass(frozen=True, slots=True)
class PullUpChoices[Team, Position: enum.Enum]:
    """Every choice of which tied teams are pulled up that allows a most even draw.

    A choice covers every bracket at once.
    """

    count: int
    _positions: type[Position]
    _options: Mapping[int, Sequence[_PullUpOption[Team, Position]]]

    @classmethod
    def most_even(
        cls,
        positions: type[Position],
        histories: Mapping[Team, History[Position]],
    ) -> Self:
        """Count the choices of who is pulled up that let every bracket seat its teams.

        Every team must be seated in a position that it is allowed in a most even
        draw. The teams must fill a whole number of debates.

        Whether a bracket can seat its teams depends on which teams are pulled up
        into it from the bracket below. So the brackets are counted from the bottom
        up: for each option that a bracket has for pulling teams up, the choices in
        the brackets below that fit with it are added up, and the top bracket's
        counts add up to the total. Below the bottom bracket there is one option,
        in which nobody is pulled up. `nth` then reads a choice off from the top
        down.
        """
        brackets = RankedBracket.of(len(positions), histories)
        allowed = allowed_places(positions, brackets, histories)
        subsets = _subsets(positions)

        nobody = dict.fromkeys(subsets, 0)
        options: list[_PullUpOption[Team, Position]] = [
            _PullUpOption(counts=[], needed=nobody, spare=nobody, choices=1),
        ]
        options_from_bottom: dict[int, list[_PullUpOption[Team, Position]]] = {}
        for bracket in reversed(brackets):
            groups = _PositionGroup.in_bracket(bracket, allowed)
            options = _PullUpOption.from_bracket(bracket, groups, subsets, options)
            options_from_bottom[bracket.points] = options
        return cls(
            count=sum(option.choices for option in options),
            _positions=positions,
            _options=dict(reversed(options_from_bottom.items())),
        )

    def nth(self, index: int) -> list[Bracket[Team, Position]]:
        """Return the brackets that the choice with this number leaves, from the top.

        The brackets are worked through from the top down, because the teams
        pulled up from a bracket have to fit the places that the bracket above has
        spare. Above the top bracket nothing is spare, and no team is pulled up
        from it.

        Raises:
            IndexError: If no choice has this number.
        """
        ticket = Ticket(index, self.count)
        allowed: dict[int, dict[Team, frozenset[Position]]] = {}
        pulled_up: dict[int, dict[Team, frozenset[Position]]] = {}
        spare = dict.fromkeys(_subsets(self._positions), 0)
        for points, options in self._options.items():
            fitting = [
                (option, option.choices) for option in options if option.fits(spare)
            ]
            option = ticket.one_of(fitting)
            allowed[points] = {}
            pulled_up[points] = {}
            for group, count in option.counts:
                chosen, rest = ticket.some_of(group.teams, count)
                pulled_up[points] |= dict.fromkeys(chosen, group.pull_up_positions)
                allowed[points] |= dict.fromkeys(rest, group.stay_positions)
            spare = option.spare

        for above, below in itertools.pairwise(allowed):
            allowed[above] |= pulled_up[below]
        return [Bracket(points, teams) for points, teams in allowed.items()]


@final
@dataclass(frozen=True, slots=True)
class Bracket[Team, Position: enum.Enum]:
    """A bracket once the pull-ups are chosen.

    `allowed` has the bracket's teams, each with the positions that a most even
    draw allows it there. A team with fewer points than the bracket was pulled up
    into it.
    """

    points: int
    allowed: Mapping[Team, frozenset[Position]]


@final
@dataclass(frozen=True, slots=True)
class _PositionGroup[Team, Position: enum.Enum]:
    """Teams of one bracket that are allowed the same positions in a most even draw.

    `stay_positions` has their positions in their own bracket, and
    `pull_up_positions` their positions in the bracket above, which is empty if
    they cannot be pulled up.
    """

    stay_positions: frozenset[Position]
    pull_up_positions: frozenset[Position]
    teams: Sequence[Team]

    @classmethod
    def in_bracket(
        cls,
        bracket: RankedBracket[Team],
        allowed: Mapping[Team, frozenset[Place[Position]]],
    ) -> list[Self]:
        """Group a bracket's teams by the places that a most even draw allows them."""
        teams = collections.defaultdict[frozenset[Place[Position]], list[Team]](list)
        for team in [*bracket.settled, *bracket.tied]:
            teams[allowed[team]].append(team)

        groups = []
        for places, members in teams.items():
            stay = [
                place.position for place in places if place.bracket == bracket.points
            ]
            pull_up = [
                place.position for place in places if place.bracket != bracket.points
            ]
            groups.append(cls(frozenset(stay), frozenset(pull_up), members))
        return groups


@final
@dataclass(frozen=True, slots=True)
class _PullUpOption[Team, Position: enum.Enum]:
    """An option for pulling teams up from a bracket: how many of each of its groups.

    A team is confined to a set of positions if it is allowed no position outside
    it, and a bracket has a place in the set for each of its positions in each
    debate. By Hall's theorem, a bracket can seat its teams exactly when no set of
    positions has more teams confined to it than it has places.

    `needed` has, for each set of positions, how many of the teams pulled up are
    confined to it in the bracket above. `spare` has how many of the bracket's own
    places in it the teams that stay do not need.

    `choices` is the number of choices of teams that this stands for, in this
    bracket and the brackets below.
    """

    counts: Sequence[tuple[_PositionGroup[Team, Position], int]]
    needed: Mapping[frozenset[Position], int]
    spare: Mapping[frozenset[Position], int]
    choices: int

    @classmethod
    def from_bracket(
        cls,
        bracket: RankedBracket[Team],
        groups: Sequence[_PositionGroup[Team, Position]],
        subsets: Sequence[frozenset[Position]],
        below: Sequence[Self],
    ) -> list[Self]:
        """List the options for pulling up as many teams as the bracket above takes.

        An option is kept if the teams that stay leave places spare that fit some
        option of the bracket below.
        """
        limits = [
            len(group.teams) if len(group.pull_up_positions) > 0 else 0
            for group in groups
        ]
        options = []
        for numbers in compositions(bracket.places_above, limits):
            counts = list(zip(groups, numbers, strict=True))
            staying = [
                (group.stay_positions, len(group.teams) - count)
                for group, count in counts
            ]
            spare = {
                subset: bracket.debates * len(subset) - teams
                for subset, teams in _confined(staying, subsets).items()
            }
            fitting = [option for option in below if option.fits(spare)]
            if len(fitting) == 0:
                continue

            pulled_up = [(group.pull_up_positions, count) for group, count in counts]
            choices_here = math.prod(
                math.comb(len(group.teams), count) for group, count in counts
            )
            choices_below = sum(option.choices for option in fitting)
            needed = _confined(pulled_up, subsets)
            options.append(cls(counts, needed, spare, choices_below * choices_here))
        return options

    def fits(self, spare: Mapping[frozenset[Position], int]) -> bool:
        """Say whether the bracket above has places spare for the teams pulled up."""
        return all(need <= spare[subset] for subset, need in self.needed.items())


def _subsets[Position: enum.Enum](
    positions: type[Position],
) -> list[frozenset[Position]]:
    """List every set of positions."""
    return [
        frozenset(subset)
        for size in range(len(positions) + 1)
        for subset in itertools.combinations(positions, size)
    ]


def _confined[Position](
    teams: Sequence[tuple[frozenset[Position], int]],
    subsets: Iterable[frozenset[Position]],
) -> dict[frozenset[Position], int]:
    """Count the teams confined to each set of positions.

    `teams` has sets of positions, each with the number of teams allowed just
    those.
    """
    return {
        subset: sum(count for allowed, count in teams if allowed <= subset)
        for subset in subsets
    }
