"""Drawing every preliminary round of a WSDC tournament before it starts.

The rules ask for this if there are fewer than 24 teams (rules 6.1 and 6.2). No two
teams meet twice, so it takes no results.
"""

import collections
import itertools
import random
from collections.abc import Mapping
from collections.abc import Sequence
from typing import final

from tabbit.debating._pairing import cheapest_pairs_within
from tabbit.debating._pairing import turn_evenly
from tabbit.debating.formats.wsdc._debates import PreliminaryDebate
from tabbit.debating.formats.wsdc._sides import Side
from tabbit.debating.positions import TeamPositions
from tabbit.debating.rounds import Preparation
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import check_seeding
from tabbit.debating.turnout import Turnout
from tabbit.exceptions import TabbitError

type Pair = tuple[int, int]


@final
class TabbitTooManyRoundsError(TabbitError):
    def __init__(self, most: int) -> None:
        super().__init__(f"Teams would meet again after {most} rounds.")
        self.most = most


def check_draw_in_advance(
    groups: Mapping[int, SeedingGroup],
    round_count: int,
) -> None:
    """Check that teams with these seeding groups can all be drawn at once.

    An odd number of teams can only be drawn if every team meets every other, where
    each team misses one round.

    Raises:
        TabbitTeamCountError: If there are too few teams, or an odd number that would
            not all meet.
        TabbitTooManyRoundsError: If some teams would have to meet twice.
        TabbitTeamsUnseededError: If only some of the teams are seeded.
    """
    is_everyone_meeting = len(groups) == round_count
    if len(groups) < len(Side) or not is_everyone_meeting:
        Turnout(len(groups), len(Side)).check()
    most = len(groups) - 1 if len(groups) % 2 == 0 else len(groups)
    if round_count > most:
        raise TabbitTooManyRoundsError(most)
    check_seeding(groups)


def draw_every_round(
    groups: Mapping[int, SeedingGroup],
    preparations: Sequence[Preparation],
    rng: random.Random,
) -> list[list[PreliminaryDebate]]:
    """Draw rounds with these preparations for teams with these seeding groups.

    Raises what `check_draw_in_advance` does.
    """
    check_draw_in_advance(groups, len(preparations))
    team_ids = rng.sample(list(groups), len(groups))
    pairs = _pair_in_turn(team_ids, len(preparations))
    is_seeded = len(set(groups.values())) > 1
    evened = _even_out_opponents(pairs, groups, rng) if is_seeded else pairs
    rounds = _give_sides(rng.sample(evened, len(evened)), preparations, rng)
    return [
        [
            PreliminaryDebate(positions=positions)
            for positions in sorted(round_, key=_lowest_team_id)
        ]
        for round_ in rounds
    ]


def _lowest_team_id(positions: TeamPositions[Side]) -> int:
    return positions.lowest_team_id


def _pair_in_turn(order: Sequence[int], round_count: int) -> list[list[Pair]]:
    """Pair teams so that none meet twice, by the circle method.

    One team stays where it is, and the others move one place round a circle after
    each round. With an odd number of teams, nobody stays, and whoever would meet
    that team misses the round.
    """
    if len(order) % 2 == 0:
        fixed, *circle = order
    else:
        fixed, circle = None, [*order]
    rounds = []
    for turn in range(round_count):
        opposite, *others = [*circle[turn:], *circle[:turn]]
        half = len(others) // 2
        pairs = list(zip(others[:half], reversed(others[half:]), strict=True))
        if fixed is not None:
            pairs.append((fixed, opposite))
        rounds.append(pairs)
    return rounds


def _even_out_opponents(
    rounds: Sequence[Sequence[Pair]],
    groups: Mapping[int, SeedingGroup],
    rng: random.Random,
) -> list[Sequence[Pair]]:
    """Draw each round again, ten times over, to suit the other rounds better.

    A round can always keep the pairs it has, so there is always a way to draw it.
    Strength is ignored for the first five times, as heeding it from the start leaves
    more teams with uneven groups. After ten, more hardly change anything.
    """
    ignored = dict.fromkeys(SeedingGroup, 0)
    weakest_first = reversed(SeedingGroup)
    strengths = {group: rank for rank, group in enumerate(weakest_first)}
    evened = [*rounds]
    for heeded in [ignored, strengths]:
        for place in [*range(len(evened))] * 5:
            others = [*evened[:place], *evened[place + 1 :]]
            evened[place] = _draw_to_suit(others, groups, heeded, rng)
    return evened


def _draw_to_suit(
    others: Sequence[Sequence[Pair]],
    groups: Mapping[int, SeedingGroup],
    strengths: Mapping[SeedingGroup, int],
    rng: random.Random,
) -> list[Pair]:
    """Pair teams that do not meet in the other rounds, for the fairest opponents.

    The rules want "approximately equal and fair sets of opponents" for all teams. The
    fairest have the least sum of squares of how often each team meets each group,
    then of how strong each team's opponents are in total. A pair costs half of what
    it adds to those sums, without what is the same however the teams are paired.

    """
    opponents: dict[int, list[int]] = {team_id: [] for team_id in groups}
    for one, other in itertools.chain.from_iterable(others):
        opponents[one].append(other)
        opponents[other].append(one)
    groups_met = {
        team_id: [groups[opponent_id] for opponent_id in opponent_ids]
        for team_id, opponent_ids in opponents.items()
    }
    strength_met = {
        team_id: sum(strengths[group] for group in met)
        for team_id, met in groups_met.items()
    }
    costs = {
        (one, other): [
            groups_met[one].count(groups[other]) + groups_met[other].count(groups[one]),
            strength_met[one] * strengths[groups[other]]
            + strength_met[other] * strengths[groups[one]],
            rng.getrandbits(64),
        ]
        for one, other in itertools.combinations(groups, 2)
        if other not in opponents[one]
    }
    return cheapest_pairs_within(costs)


def _give_sides(
    rounds: Sequence[Sequence[Pair]],
    preparations: Sequence[Preparation],
    rng: random.Random,
) -> list[list[TeamPositions[Side]]]:
    """Give every team each side as often as the other, or one debate off.

    That holds over all of its debates, and over its prepared and impromptu debates
    apart. A team with an odd number of each is paired with itself, so that the side
    that it has more often in one kind is the side that it has less often in the
    other.

    The sides would be as even with every one of them swapped, so lots decide that.
    """
    debates = [
        ((one, preparation), (other, preparation))
        for pairs, preparation in zip(rounds, preparations, strict=True)
        for one, other in pairs
    ]
    debate_counts = collections.Counter(itertools.chain.from_iterable(debates))
    team_ids = {team_id for team_id, _ in debate_counts}
    with_themselves = [
        ((team_id, Preparation.PREPARED), (team_id, Preparation.IMPROMPTU))
        for team_id in team_ids
        if all(debate_counts[team_id, kind] % 2 == 1 for kind in Preparation)
    ]
    turned = turn_evenly([*debates, *with_themselves])
    if rng.choice([True, False]):
        turned = [(other, one) for one, other in turned]
    in_turn = iter(turned)
    return [
        [
            TeamPositions.in_order(Side, [proposition_id, opposition_id])
            for (proposition_id, _), (opposition_id, _) in itertools.islice(
                in_turn,
                len(pairs),
            )
        ]
        for pairs in rounds
    ]
