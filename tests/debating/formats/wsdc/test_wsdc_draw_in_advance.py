import collections
import itertools
import random

import pytest
from hypothesis import given
from hypothesis import settings
from hypothesis import strategies as st

from tabbit.debating.formats.wsdc import Side
from tabbit.debating.formats.wsdc import TabbitTooManyRoundsError
from tabbit.debating.formats.wsdc import draw_every_round
from tabbit.debating.rounds import Preparation
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TabbitTeamsUnseededError
from tabbit.debating.turnout import TabbitTeamCountError


def _in_groups(team_count: int) -> dict[int, SeedingGroup]:
    """Give the teams seeding groups in turn, starting with the strongest."""
    groups = [SeedingGroup.A, SeedingGroup.B, SeedingGroup.C, SeedingGroup.D]
    team_ids = range(1, team_count + 1)
    return dict(zip(team_ids, itertools.cycle(groups), strict=False))


@pytest.mark.parametrize(
    "team_count",
    [
        pytest.param(10, id="even"),
        pytest.param(9, id="odd"),
    ],
)
def test_ten_teams_or_fewer_all_meet_in_nine_rounds(team_count: int) -> None:
    """Rule 6.1 has each meet every other. Each of nine teams misses one round."""
    rounds = draw_every_round(
        _in_groups(team_count),
        [Preparation.IMPROMPTU] * 9,
        random.Random(1),
    )

    pairs = [
        tuple(sorted(debate.positions.team_ids.values()))
        for debates in rounds
        for debate in debates
    ]
    assert sorted(pairs) == [*itertools.combinations(range(1, team_count + 1), 2)]


@settings(max_examples=10, deadline=None)
@given(
    team_count=st.sampled_from([12, 14, 16, 18, 20, 22]),
    rng=st.randoms(use_true_random=True),
)
def test_more_than_ten_teams_each_meet_eight_others(
    team_count: int,
    rng: random.Random,
) -> None:
    """Rule 6.2 asks for this, with every team in each of the eight rounds."""
    groups = _in_groups(team_count)

    rounds = draw_every_round(groups, [Preparation.IMPROMPTU] * 8, rng)

    opponents: dict[int, set[int]] = {team_id: set() for team_id in groups}
    for debates in rounds:
        in_round = []
        for debate in debates:
            one, other = debate.positions.team_ids.values()
            opponents[one].add(other)
            opponents[other].add(one)
            in_round.extend([one, other])
        assert sorted(in_round) == [*groups]
    assert {len(opponent_ids) for opponent_ids in opponents.values()} == {8}


@given(
    preparations=st.lists(st.sampled_from(Preparation), min_size=1, max_size=9),
    rng=st.randoms(use_true_random=True),
)
def test_every_team_has_each_side_as_often_or_one_debate_off(
    preparations: list[Preparation],
    rng: random.Random,
) -> None:
    """That holds over all the rounds, and over the prepared and impromptu ones."""
    groups = dict.fromkeys(range(1, 11), SeedingGroup.UNSEEDED)

    rounds = draw_every_round(groups, preparations, rng)

    leads = collections.Counter[tuple[int, Preparation]]()
    for debates, preparation in zip(rounds, preparations, strict=True):
        for debate in debates:
            leads[debate.positions.team_ids[Side.PROPOSITION], preparation] += 1
            leads[debate.positions.team_ids[Side.OPPOSITION], preparation] -= 1
    for team_id in groups:
        prepared = leads[team_id, Preparation.PREPARED]
        impromptu = leads[team_id, Preparation.IMPROMPTU]
        assert abs(prepared) <= 1
        assert abs(impromptu) <= 1
        assert abs(prepared + impromptu) <= 1


def test_sixteen_teams_each_meet_two_from_every_seeding_group() -> None:
    """Rule 6.2 wants opponents that are as fair for every team."""
    groups = _in_groups(16)

    rounds = draw_every_round(groups, [Preparation.IMPROMPTU] * 8, random.Random(1))

    groups_met = collections.Counter[tuple[int, SeedingGroup]]()
    for debate in itertools.chain.from_iterable(rounds):
        one, other = debate.positions.team_ids.values()
        groups_met[one, groups[other]] += 1
        groups_met[other, groups[one]] += 1
    assert set(groups_met.values()) == {2}


def test_opponents_are_about_as_strong_if_the_groups_cannot_be_even() -> None:
    """Eighteen teams could otherwise meet the strongest or the weakest more often."""
    groups = _in_groups(18)
    strengths = {
        SeedingGroup.A: 3,
        SeedingGroup.B: 2,
        SeedingGroup.C: 1,
        SeedingGroup.D: 0,
    }

    rounds = draw_every_round(groups, [Preparation.IMPROMPTU] * 8, random.Random(1))

    strength_met = collections.Counter[int]()
    for debate in itertools.chain.from_iterable(rounds):
        one, other = debate.positions.team_ids.values()
        strength_met[one] += strengths[groups[other]]
        strength_met[other] += strengths[groups[one]]
    assert max(strength_met.values()) - min(strength_met.values()) <= 2


@pytest.mark.parametrize(
    ("groups", "round_count", "error"),
    [
        pytest.param(_in_groups(11), 8, TabbitTeamCountError, id="odd number of teams"),
        pytest.param(_in_groups(8), 8, TabbitTooManyRoundsError, id="too many rounds"),
        pytest.param(
            {1: SeedingGroup.A, 2: SeedingGroup.UNSEEDED},
            1,
            TabbitTeamsUnseededError,
            id="one team unseeded",
        ),
    ],
)
def test_draw_that_could_not_be_fair_is_refused(
    groups: dict[int, SeedingGroup],
    round_count: int,
    error: type[Exception],
) -> None:
    """Someone would have a bye, meet a team twice, or have no known strength."""
    with pytest.raises(error):
        draw_every_round(
            groups,
            [Preparation.IMPROMPTU] * round_count,
            random.Random(1),
        )
