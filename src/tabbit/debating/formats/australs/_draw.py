"""Drawing the preliminary rounds of an Australs tournament.

References to sections are to the constitution.
"""

import itertools
import random
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from operator import attrgetter
from typing import assert_never
from typing import final

from tabbit.debating._pairing import cheapest_pairs_within
from tabbit.debating.formats.australs._debates import PreliminaryDebate
from tabbit.debating.formats.australs._regulations import PullUp
from tabbit.debating.formats.australs._regulations import Regulations
from tabbit.debating.formats.australs._regulations import TeamRanking
from tabbit.debating.formats.australs._sides import Side
from tabbit.debating.formats.australs._standings import rank_teams
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.rounds import list_debates
from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import TeamStanding
from tabbit.debating.teams import Entrant
from tabbit.debating.teams import NoInstitution
from tabbit.debating.turnout import Turnout


def draw(
    available: Collection[int],
    entrants: Mapping[int, Entrant],
    earlier_rounds: Sequence[PreliminaryRound[PreliminaryDebate]],
    regulations: Regulations,
    rng: random.Random,
) -> list[PreliminaryDebate]:
    """Draw a round for the available teams, by lot if it is the first.

    The debates are listed by the lowest team ID in each, so that their order says
    nothing about which bracket a debate is in.

    Raises:
        TabbitTeamCountError: If there are no teams, or an odd number of them.
        TabbitRoundUnfinishedError: If an earlier round has not been drawn, or has a
            debate without a result.
    """
    Turnout(len(available), len(Side)).check()
    debates = list_debates(earlier_rounds)
    if any(len(earlier.debates) == 0 for earlier in earlier_rounds) or any(
        debate.outcome is Undecided for debate in debates
    ):
        raise TabbitRoundUnfinishedError

    clashes = Clashes.of(entrants, debates)
    if len(earlier_rounds) == 0:
        pairs = _pair_by_lot(available, clashes, rng)
    else:
        ranking = regulations.team_ranking
        standings = [
            standing
            for standing in rank_teams(entrants, debates, ranking, available)
            if standing.team_id in available
        ]
        in_order = sorted(
            rng.sample(standings, len(standings)),
            key=attrgetter("rank"),
        )
        times_pulled_up = _count_pull_ups(entrants, debates, ranking)
        order = PullUpOrder(regulations.pull_up, times_pulled_up)
        pairs = _pair_brackets(in_order, order, clashes)

    drawn = [
        PreliminaryDebate(
            positions=_give_sides(pair, debates, rng),
            marking=regulations.marking,
        )
        for pair in pairs
    ]
    return sorted(drawn, key=_lowest_team_id)


def _lowest_team_id(debate: PreliminaryDebate) -> int:
    return debate.positions.lowest_team_id


type Pair = tuple[int, int]


@final
@dataclass(frozen=True, slots=True)
class Clashes:
    """Which teams should not meet, because they have already or are teammates at home.

    A rematch is worse than two teams from the same institution.
    """

    opponent_ids: Mapping[int, Collection[int]]
    institution_ids: Mapping[int, int | NoInstitution]

    @classmethod
    def of(
        cls,
        entrants: Mapping[int, Entrant],
        debates: Iterable[PreliminaryDebate],
    ) -> Clashes:
        opponent_ids: dict[int, list[int]] = {team_id: [] for team_id in entrants}
        for debate in debates:
            for team_id in debate.positions.team_ids.values():
                opponent_ids[team_id] += debate.positions.opponent_ids(team_id)
        return cls(
            opponent_ids=opponent_ids,
            institution_ids={
                team_id: entrant.institution_id for team_id, entrant in entrants.items()
            },
        )

    def is_rematch(self, one: int, other: int) -> bool:
        return other in self.opponent_ids[one]

    def is_same_institution(self, one: int, other: int) -> bool:
        institution_id = self.institution_ids[one]
        return (
            institution_id is not NoInstitution
            and institution_id == self.institution_ids[other]
        )

    def between(self, one: int, other: int) -> tuple[bool, bool]:
        """Say what is wrong with two teams meeting, so that the worst sorts last."""
        return self.is_rematch(one, other), self.is_same_institution(one, other)


def _pair_by_lot(
    team_ids: Collection[int],
    clashes: Clashes,
    rng: random.Random,
) -> list[Pair]:
    """Pair teams by chance, with as few from the same institution as possible."""
    costs = {
        (one, other): [clashes.is_same_institution(one, other), rng.getrandbits(64)]
        for one, other in itertools.combinations(team_ids, 2)
    }
    return cheapest_pairs_within(costs)


@final
@dataclass(frozen=True, slots=True)
class PullUpOrder:
    pull_up: PullUp
    times_pulled_up: Mapping[int, int]

    def of(self, bracket: Sequence[TeamStanding]) -> list[TeamStanding]:
        """List a bracket's teams in the order that they would be pulled up."""
        match self.pull_up:
            case PullUp.BEST_TEAM:
                return [*bracket]
            case PullUp.LEAST_PULLED_UP:
                eligible_count = max(2, len(bracket) // 4)
                eligible = sorted(bracket[:eligible_count], key=self._priority)
                return [*eligible, *bracket[eligible_count:]]
            case _:  # pragma: no cover
                assert_never(self.pull_up)

    def _priority(self, standing: TeamStanding) -> tuple[int, int | Fraction]:
        speaker_points = standing.record.measures[TeamMeasure.SPEAKER_POINTS]
        return self.times_pulled_up[standing.team_id], -speaker_points


def _count_pull_ups(
    team_ids: Collection[int],
    debates: Iterable[PreliminaryDebate],
    ranking: TeamRanking,
) -> dict[int, int]:
    """Count how often each team has met one from a higher bracket.

    The debates are in the order of their rounds.
    """
    debate_counts = dict.fromkeys(team_ids, 0)
    wins = dict.fromkeys(team_ids, 0)
    brackets = dict.fromkeys(team_ids, Fraction())
    pull_ups = dict.fromkeys(team_ids, 0)
    for debate in debates:
        for team_id in debate.positions.pulled_up(brackets):
            pull_ups[team_id] += 1
        for team_id, result in debate.team_results().items():
            debate_counts[team_id] += 1
            wins[team_id] += result.has_won
            brackets[team_id] = ranking.score(wins[team_id], debate_counts[team_id])
    return pull_ups


def _pair_brackets(
    standings: Sequence[TeamStanding],
    order: PullUpOrder,
    clashes: Clashes,
) -> list[Pair]:
    """Pair teams from the same bracket, given all of them in order from the best.

    If a bracket has an odd number of teams, its last team meets one that is pulled up
    from the bracket below.
    """
    brackets = [
        [*bracket]
        for _, bracket in itertools.groupby(standings, attrgetter("record.bracket"))
    ]
    pairs: list[Pair] = []
    while len(brackets) > 0:
        bracket, *rest = brackets
        if len(bracket) % 2 == 1:
            below, *_ = rest
            last, pulled_up = _choose_pull_up(bracket, order.of(below), clashes)
            pairs.append((last.team_id, pulled_up.team_id))
            bracket.remove(last)
            below.remove(pulled_up)
        pairs += _pair_bracket([standing.team_id for standing in bracket], clashes)
        brackets = [remaining for remaining in rest if len(remaining) > 0]
    return pairs


def _choose_pull_up(
    bracket: Sequence[TeamStanding],
    below: Sequence[TeamStanding],
    clashes: Clashes,
) -> tuple[TeamStanding, TeamStanding]:
    """Choose which team of a bracket meets which of those that could be pulled up.

    If the first choices clash, the next team below is tried, and then the next team up
    in the bracket. If all of those clash, the least bad of them meet.
    """
    *others, last = bracket
    first, *others_below = below
    choices = [
        (last, first),
        *((last, second) for second in others_below[:1]),
        *((next_to_last, first) for next_to_last in others[-1:]),
    ]

    def clashes_between(pair: tuple[TeamStanding, TeamStanding]) -> tuple[bool, bool]:
        one, other = pair
        return clashes.between(one.team_id, other.team_id)

    return min(choices, key=clashes_between)


@final
@dataclass(frozen=True, slots=True)
class Pairing:
    """The debates of the top part of a bracket, and what is wrong with them."""

    pairs: Sequence[Pair]
    rematches: int
    same_institution: int
    swaps: int

    def followed_by(
        self, pairs: Sequence[Pair], clashes: Clashes, swaps: int
    ) -> Pairing:
        return Pairing(
            pairs=[*self.pairs, *pairs],
            rematches=self.rematches
            + sum(clashes.is_rematch(one, other) for one, other in pairs),
            same_institution=self.same_institution
            + sum(clashes.is_same_institution(one, other) for one, other in pairs),
            swaps=self.swaps + swaps,
        )


def _pair_bracket(team_ids: Sequence[int], clashes: Clashes) -> Sequence[Pair]:
    """Pair the top half of a bracket with the bottom half, each in order.

    To avoid clashes, a debate can swap its lower team with the debate just above or
    below it (sections 55.10 to 55.13). Each debate swaps once at most. `best` has the
    best way to pair off each number of debates, counted from the top.
    """
    middle = len(team_ids) // 2
    pairs = [*zip(team_ids[:middle], team_ids[middle:], strict=True)]
    faults = attrgetter("rematches", "same_institution", "swaps")
    best: list[Pairing] = [Pairing(pairs=[], rematches=0, same_institution=0, swaps=0)]
    for place, (upper, lower) in enumerate(pairs):
        ways = [best[-1].followed_by([(upper, lower)], clashes, swaps=0)]
        if place > 0:
            upper_above, lower_above = pairs[place - 1]
            swapped = [(upper_above, lower), (upper, lower_above)]
            ways.append(best[-2].followed_by(swapped, clashes, swaps=1))
        best.append(min(ways, key=faults))
    return best[-1].pairs


def _give_sides(
    pair: Pair,
    debates: Iterable[PreliminaryDebate],
    rng: random.Random,
) -> TeamPositions[Side]:
    """Put the team that has been affirmative less often on that side.

    Chance decides if both have been as often.
    """
    leaning = dict.fromkeys(pair, 0)
    for debate in debates:
        for side, team_id in debate.positions.team_ids.items():
            if team_id in leaning:
                leaning[team_id] += 1 if side == Side.AFFIRMATIVE else -1

    def times_more_affirmative(team_id: int) -> int:
        return leaning[team_id]

    in_order = sorted(rng.sample(pair, 2), key=times_more_affirmative)
    return TeamPositions.in_order(Side, in_order)
