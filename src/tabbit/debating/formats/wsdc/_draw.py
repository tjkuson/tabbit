"""Drawing the preliminary rounds of a WSDC tournament.

References to sections are to the Procedures for Power-Pairing of August 2026.
"""

import itertools
import random
from collections.abc import Callable
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from statistics import mean
from typing import Self
from typing import final

from tabbit.debating._pairing import cheapest_pairs_within
from tabbit.debating.formats.wsdc._debates import PreliminaryDebate
from tabbit.debating.formats.wsdc._regulations import BallotCount
from tabbit.debating.formats.wsdc._sides import Side
from tabbit.debating.formats.wsdc._standings import rank_teams
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.rounds import list_debates
from tabbit.debating.standings import TeamStanding
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import check_seeding
from tabbit.debating.turnout import Turnout


def draw(
    available: Collection[int],
    groups: Mapping[int, SeedingGroup],
    schedule: DrawnRoundByRound,
    preparation: Preparation,
    earlier_rounds: Sequence[PreliminaryRound[PreliminaryDebate]],
    later_rounds: Sequence[Preparation],
    ballot_count: BallotCount,
    rng: random.Random,
) -> list[PreliminaryDebate]:
    """Draw a round for the available teams, given the seeding group of every team.

    The debates are listed by the lowest team ID in each, so that their order says
    nothing about which bracket a debate is in.

    Raises:
        TabbitTeamCountError: If there are no teams, or an odd number of them.
        TabbitRoundUnfinishedError: If an earlier round has not been drawn, or the
            round is power-paired and an earlier one has a debate without a result.
        TabbitTeamsUnseededError: If the round is seeded, and only some of the teams
            are.
    """
    records = _record_teams(groups, preparation, earlier_rounds, later_rounds)
    teams = [records[team_id] for team_id in available]
    Turnout(len(teams), len(Side)).check()
    if any(len(earlier.debates) == 0 for earlier in earlier_rounds):
        raise TabbitRoundUnfinishedError

    if schedule.is_seeded(len(earlier_rounds)):
        check_seeding({team.team_id: team.group for team in teams})
        if len(earlier_rounds) == 0:
            debates = _draw_first_round(teams, rng)
        else:
            debates = _draw_second_round(teams, rng)
    else:
        earlier_debates = list_debates(earlier_rounds)
        if any(debate.outcome is Undecided for debate in earlier_debates):
            raise TabbitRoundUnfinishedError
        standings = rank_teams(groups, earlier_debates, ballot_count)
        pull_ups = _count_pull_ups(groups, schedule, earlier_rounds, ballot_count)
        debates = _draw_power_paired_round(teams, standings, pull_ups, rng)
    return sorted(debates, key=_lowest_team_id)


def _lowest_team_id(debate: PreliminaryDebate) -> int:
    return debate.positions.lowest_team_id


@final
@dataclass(frozen=True, slots=True)
class SideRecord:
    """The sides that a team has had, and how many rounds are left to even them out."""

    sides: Sequence[Side]
    rounds_left: int

    def unevenness_after(self, side: Side) -> int:
        """Count how many more debates one side would have than the other."""
        sides = [*self.sides, side]
        return abs(sides.count(Side.PROPOSITION) - sides.count(Side.OPPOSITION))

    def is_past_limit_after(self, side: Side) -> bool:
        """Say whether the team is bound to finish over one debate from even sides."""
        least_unevenness = self.unevenness_after(side) - self.rounds_left
        return least_unevenness // 2 > 1


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DrawnTeam:
    """A team, and what the draws before this one gave it."""

    team_id: int
    group: SeedingGroup
    overall: SideRecord
    same_preparation: SideRecord
    opponent_ids: Sequence[int]
    groups_met: Sequence[SeedingGroup]


def _record_teams(
    groups: Mapping[int, SeedingGroup],
    preparation: Preparation,
    earlier_rounds: Iterable[PreliminaryRound[PreliminaryDebate]],
    later_rounds: Sequence[Preparation],
) -> dict[int, DrawnTeam]:
    sides: dict[int, list[Side]] = {team_id: [] for team_id in groups}
    same_preparation: dict[int, list[Side]] = {team_id: [] for team_id in groups}
    opponent_ids: dict[int, list[int]] = {team_id: [] for team_id in groups}
    for earlier in earlier_rounds:
        for debate in earlier.debates.values():
            for side, team_id in debate.positions.team_ids.items():
                sides[team_id].append(side)
                opponent_ids[team_id] += debate.positions.opponent_ids(team_id)
                if earlier.preparation == preparation:
                    same_preparation[team_id].append(side)
    return {
        team_id: DrawnTeam(
            team_id=team_id,
            group=group,
            overall=SideRecord(sides[team_id], len(later_rounds)),
            same_preparation=SideRecord(
                same_preparation[team_id],
                later_rounds.count(preparation),
            ),
            opponent_ids=opponent_ids[team_id],
            groups_met=[groups[opponent_id] for opponent_id in opponent_ids[team_id]],
        )
        for team_id, group in groups.items()
    }


@final
@dataclass(frozen=True, slots=True, order=True)
class SideCost:
    """How uneven two teams' sides would be, with the worst fault first."""

    past_limit: int
    past_limit_in_same_preparation: int
    unevenness: int
    unevenness_in_same_preparation: int

    @classmethod
    def of(cls, teams: ByPosition[Side, DrawnTeam]) -> Self:
        overall = [(team.overall, side) for side, team in teams.values.items()]
        same_preparation = [
            (team.same_preparation, side) for side, team in teams.values.items()
        ]
        return cls(
            past_limit=sum(
                record.is_past_limit_after(side) for record, side in overall
            ),
            past_limit_in_same_preparation=sum(
                record.is_past_limit_after(side) for record, side in same_preparation
            ),
            unevenness=sum(
                record.unevenness_after(side) ** 2 for record, side in overall
            ),
            unevenness_in_same_preparation=sum(
                record.unevenness_after(side) ** 2 for record, side in same_preparation
            ),
        )


def _ways_to_give_sides(
    one: DrawnTeam,
    other: DrawnTeam,
) -> list[ByPosition[Side, DrawnTeam]]:
    return [
        ByPosition.in_order(Side, [one, other]),
        ByPosition.in_order(Side, [other, one]),
    ]


def _least_side_cost(one: DrawnTeam, other: DrawnTeam) -> SideCost:
    return min(SideCost.of(way) for way in _ways_to_give_sides(one, other))


def _fairest_sides(
    one: DrawnTeam,
    other: DrawnTeam,
    rng: random.Random,
) -> TeamPositions[Side]:
    """Give two teams the sides that cost the least, by lot if both ways do."""
    least = _least_side_cost(one, other)
    ways = _ways_to_give_sides(one, other)
    return _to_positions(rng.choice([way for way in ways if SideCost.of(way) == least]))


def _to_positions(teams: ByPosition[Side, DrawnTeam]) -> TeamPositions[Side]:
    return TeamPositions.in_order(Side, [teams.of(side).team_id for side in Side])


def _pair_off(
    teams: Collection[DrawnTeam],
    cost: Callable[[DrawnTeam, DrawnTeam], Sequence[int]],
    rng: random.Random,
) -> list[tuple[DrawnTeam, DrawnTeam]]:
    """Pair the teams at the least total cost, with chance deciding between equals."""
    by_id = {team.team_id: team for team in teams}
    costs = {
        (one.team_id, other.team_id): [*cost(one, other), rng.getrandbits(64)]
        for one, other in itertools.combinations(teams, 2)
    }
    return [(by_id[one], by_id[other]) for one, other in cheapest_pairs_within(costs)]


def _draw_first_round(
    teams: Collection[DrawnTeam],
    rng: random.Random,
) -> list[PreliminaryDebate]:
    """Pair the teams of groups A and D with those of B and C.

    Of the teams in A and D, those that meet group B are on the proposition as often
    as those that meet group C. Otherwise the second round, where they swap groups,
    could not also give each team the side that it has not had. Taking the pairs from
    A and B, and from D and C, before the rest does the same for teams in B and C.
    """

    def cost(one: DrawnTeam, other: DrawnTeam) -> list[int]:
        return [_seeding_faults(one, other)]

    def is_later(pair: tuple[DrawnTeam, DrawnTeam]) -> bool:
        return {team.group for team in pair} not in [
            {SeedingGroup.A, SeedingGroup.B},
            {SeedingGroup.D, SeedingGroup.C},
        ]

    side_order = rng.sample(list(Side), 2)
    turns = {
        SeedingGroup.B: itertools.cycle(side_order),
        SeedingGroup.C: itertools.cycle(side_order),
    }
    debates = []
    pairs = _pair_off(teams, cost, rng)
    for pair in sorted(rng.sample(pairs, len(pairs)), key=is_later):
        one, other = rng.sample(pair, 2)
        match one.group, other.group:
            case (
                SeedingGroup.A | SeedingGroup.D,
                SeedingGroup.B | SeedingGroup.C as met,
            ):
                side = next(turns[met])
            case (
                SeedingGroup.B | SeedingGroup.C as met,
                SeedingGroup.A | SeedingGroup.D,
            ):
                side = next(turns[met]).other
            case _:
                side = Side.PROPOSITION
        by_side = frozendict({side: one.team_id, side.other: other.team_id})
        debates.append(PreliminaryDebate(positions=TeamPositions(Side, by_side)))
    return debates


def _draw_second_round(
    teams: Collection[DrawnTeam],
    rng: random.Random,
) -> list[PreliminaryDebate]:
    """Give each team its other side (section 2.8) and other group (section 2.6).

    The rules let a team from groups B and C meet two from the same group, but the
    draw avoids that where it can.
    """

    def cost(one: DrawnTeam, other: DrawnTeam) -> list[int]:
        side_cost = _least_side_cost(one, other)
        return [
            one.opponent_ids.count(other.team_id),
            side_cost.past_limit,
            side_cost.past_limit_in_same_preparation,
            side_cost.unevenness,
            side_cost.unevenness_in_same_preparation,
            _seeding_faults(one, other),
            one.groups_met.count(other.group) + other.groups_met.count(one.group),
        ]

    return [
        PreliminaryDebate(positions=_fairest_sides(one, other, rng))
        for one, other in _pair_off(teams, cost, rng)
    ]


def _seeding_faults(one: DrawnTeam, other: DrawnTeam) -> int:
    """Count what is wrong with two teams meeting in a seeded round.

    By section 2.6, each team from groups A and D meets one team from group B and one
    from group C.
    """
    match one.group, other.group:
        case (SeedingGroup.UNSEEDED, _) | (_, SeedingGroup.UNSEEDED):
            return 0
        case (
            SeedingGroup.A | SeedingGroup.D,
            SeedingGroup.B | SeedingGroup.C as group,
        ):
            return one.groups_met.count(group)
        case (
            SeedingGroup.B | SeedingGroup.C as group,
            SeedingGroup.A | SeedingGroup.D,
        ):
            return other.groups_met.count(group)
        case _:
            return 1


def _draw_power_paired_round(
    teams: Collection[DrawnTeam],
    standings: Collection[TeamStanding],
    pull_ups: Mapping[int, int],
    rng: random.Random,
) -> list[PreliminaryDebate]:
    """Pair teams on the same number of wins, as far as that can be done.

    The costs of a pair are in the order of priority that `docs/reference/wsdc.md`
    sets out.
    """
    wins = {standing.team_id: standing.record.points for standing in standings}
    passed_over = _count_passed_over(teams, standings)

    def cost(one: DrawnTeam, other: DrawnTeam) -> list[int]:
        lower = one if wins[one.team_id] < wins[other.team_id] else other
        gap = abs(wins[one.team_id] - wins[other.team_id])
        side_cost = _least_side_cost(one, other)
        return [
            one.opponent_ids.count(other.team_id),
            side_cost.past_limit,
            side_cost.past_limit_in_same_preparation,
            gap**2,
            pull_ups[lower.team_id] if gap > 0 else 0,
            passed_over[lower.team_id] if gap > 0 else 0,
            side_cost.unevenness,
            side_cost.unevenness_in_same_preparation,
        ]

    return [
        PreliminaryDebate(positions=_fairest_sides(one, other, rng))
        for one, other in _pair_off(teams, cost, rng)
    ]


def _count_pull_ups(
    team_ids: Collection[int],
    schedule: DrawnRoundByRound,
    earlier_rounds: Sequence[PreliminaryRound[PreliminaryDebate]],
    ballot_count: BallotCount,
) -> dict[int, int]:
    """Count how often each team has met one that had more wins.

    The seeded rounds are left out, because they do not go by wins.
    """
    pull_ups = dict.fromkeys(team_ids, 0)
    for rounds_before, earlier in enumerate(earlier_rounds):
        if schedule.is_seeded(rounds_before):
            continue
        debates_before = list_debates(earlier_rounds[:rounds_before])
        standings = rank_teams(team_ids, debates_before, ballot_count)
        wins = {standing.team_id: standing.record.points for standing in standings}
        for debate in earlier.debates.values():
            for team_id in debate.positions.pulled_up(wins):
                pull_ups[team_id] += 1
    return pull_ups


def _count_passed_over(
    teams: Collection[DrawnTeam],
    standings: Collection[TeamStanding],
) -> dict[int, int]:
    """Count the teams that each team's bracket would sooner pull up.

    They are the teams whose opponents have a lower rank on average. A team that has
    had no opponents is the last to be pulled up.
    """
    ranks = {standing.team_id: Fraction(standing.rank) for standing in standings}
    average_rank = {
        team.team_id: (
            mean(ranks[opponent_id] for opponent_id in team.opponent_ids)
            if len(team.opponent_ids) > 0
            else Fraction()
        )
        for team in teams
    }
    brackets: dict[int, list[int]] = {}
    for standing in standings:
        if standing.team_id in average_rank:
            brackets.setdefault(standing.record.points, []).append(standing.team_id)
    return {
        team_id: sum(average_rank[team_id] < average_rank[other] for other in bracket)
        for bracket in brackets.values()
        for team_id in bracket
    }
