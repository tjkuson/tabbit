import collections
import random
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction
from typing import Literal

import pytest
from hypothesis import given
from hypothesis import settings
from hypothesis import strategies as st

from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.formats.wsdc import BallotCount
from tabbit.debating.formats.wsdc import PanelDecision
from tabbit.debating.formats.wsdc import PreliminaryDebate
from tabbit.debating.formats.wsdc import ReplyMarks
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.formats.wsdc import SubstantiveMarks
from tabbit.debating.formats.wsdc import TeamMarks
from tabbit.debating.formats.wsdc import TeamSpeakers
from tabbit.debating.formats.wsdc import draw
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.rounds import list_debates
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TabbitTeamsUnseededError
from tabbit.debating.turnout import TabbitTeamCountError


def _unseeded(team_count: int) -> dict[int, SeedingGroup]:
    return dict.fromkeys(range(1, team_count + 1), SeedingGroup.UNSEEDED)


def _draw(
    groups: Mapping[int, SeedingGroup],
    earlier_rounds: Sequence[PreliminaryRound[PreliminaryDebate]],
    rng: random.Random,
    *,
    seeded_rounds: Literal[0, 2],
    preparation: Preparation = Preparation.IMPROMPTU,
    later_rounds: Sequence[Preparation] = (),
) -> list[PreliminaryDebate]:
    return draw(
        available=groups,
        groups=groups,
        schedule=DrawnRoundByRound(seeded_rounds),
        preparation=preparation,
        earlier_rounds=earlier_rounds,
        later_rounds=later_rounds,
        ballot_count=BallotCount.EVERY_BALLOT,
        rng=rng,
    )


def _marks(style: int) -> TeamMarks:
    speech = SubstantiveMarks(
        style=Fraction(style),
        content=Fraction(28),
        strategy=Fraction(14),
        points_of_information=Fraction(0),
    )
    reply = ReplyMarks(style=Fraction(14), content=Fraction(14), strategy=Fraction(7))
    return TeamMarks(substantive=(speech, speech, speech), reply=reply)


def _decision(*, proposition: int, opposition: int) -> PanelDecision:
    """Decide a debate by the marks for style that one judge gave each team."""
    marks = [_marks(proposition), _marks(opposition)]
    ballot = JudgeBallot(ByPosition.in_order(Side, marks))
    return PanelDecision(
        speakers=ByPosition.in_order(
            Side,
            [
                TeamSpeakers(announced=(1, 2, 3), substantive=(1, 2, 3), reply=1),
                TeamSpeakers(announced=(4, 5, 6), substantive=(4, 5, 6), reply=4),
            ],
        ),
        ballots=PanelBallots(frozendict({JudgeId(1): ballot})),
    )


def _round(
    preparation: Preparation,
    debates: Iterable[PreliminaryDebate],
) -> PreliminaryRound[PreliminaryDebate]:
    return PreliminaryRound(
        id=1,
        preparation=preparation,
        debates={DebateId(number): debate for number, debate in enumerate(debates)},
    )


def _debate(
    proposition: int,
    opposition: int,
    decision: PanelDecision,
) -> PreliminaryDebate:
    return PreliminaryDebate(
        positions=TeamPositions.in_order(Side, [proposition, opposition]),
        outcome=decision,
    )


@given(teams_per_group=st.integers(1, 6), rng=st.randoms(use_true_random=True))
def test_seeded_rounds_give_every_team_both_sides_and_two_groups_of_opponents(
    teams_per_group: int,
    rng: random.Random,
) -> None:
    """Sections 2.6 and 2.8 of the procedures ask for this in the first two rounds."""
    groups_to_meet = {
        SeedingGroup.A: {SeedingGroup.B, SeedingGroup.C},
        SeedingGroup.B: {SeedingGroup.A, SeedingGroup.D},
        SeedingGroup.C: {SeedingGroup.A, SeedingGroup.D},
        SeedingGroup.D: {SeedingGroup.B, SeedingGroup.C},
    }
    groups = dict(enumerate([*groups_to_meet] * teams_per_group, start=1))

    first = _draw(
        groups,
        [],
        rng,
        seeded_rounds=2,
        preparation=Preparation.PREPARED,
    )
    second = _draw(
        groups,
        [_round(Preparation.PREPARED, first)],
        rng,
        seeded_rounds=2,
        preparation=Preparation.PREPARED,
    )

    sides: dict[int, set[Side]] = {team_id: set() for team_id in groups}
    groups_met: dict[int, set[SeedingGroup]] = {team_id: set() for team_id in groups}
    for debate in [*first, *second]:
        for side, team_id in debate.positions.team_ids.items():
            sides[team_id].add(side)
            [opponent_id] = debate.positions.opponent_ids(team_id)
            groups_met[team_id].add(groups[opponent_id])
    for team_id, group in groups.items():
        assert sides[team_id] == {Side.PROPOSITION, Side.OPPOSITION}
        assert groups_met[team_id] == groups_to_meet[group]


@settings(max_examples=10, deadline=None)
@given(rng=st.randoms(use_true_random=True))
def test_nobody_meets_twice_or_has_more_than_five_debates_on_a_side(
    rng: random.Random,
) -> None:
    """Sections 3.9 and 3.10 ask for this over eight rounds, whoever wins them."""
    preparations = [Preparation.PREPARED] * 2 + [Preparation.IMPROMPTU] * 6
    decisions = [
        _decision(proposition=29, opposition=28),
        _decision(proposition=28, opposition=29),
    ]
    rounds: list[PreliminaryRound[PreliminaryDebate]] = []
    for number, preparation in enumerate(preparations, start=1):
        drawn = _draw(
            _unseeded(24),
            rounds,
            rng,
            seeded_rounds=2,
            preparation=preparation,
            later_rounds=preparations[number:],
        )
        held = [replace(debate, outcome=rng.choice(decisions)) for debate in drawn]
        rounds.append(_round(preparation, held))

    debates = list_debates(rounds)
    pairs = {frozenset(debate.positions.team_ids.values()) for debate in debates}
    proposed = collections.Counter(
        debate.positions.team_ids[Side.PROPOSITION] for debate in debates
    )
    assert len(pairs) == 8 * 12
    assert all(3 <= proposed[team_id] <= 5 for team_id in range(1, 25))


@given(rng=st.randoms())
def test_teams_meet_others_with_as_many_wins(rng: random.Random) -> None:
    """By section 3.4, the two winners meet, and so do the two losers."""
    won = _decision(proposition=29, opposition=28)
    first_round = _round(
        Preparation.IMPROMPTU,
        [_debate(1, 2, won), _debate(3, 4, won)],
    )

    debates = _draw(_unseeded(4), [first_round], rng, seeded_rounds=0)

    assert [set(debate.positions.team_ids.values()) for debate in debates] == [
        {1, 3},
        {2, 4},
    ]


@given(rng=st.randoms())
def test_teams_meet_others_that_need_the_other_side(rng: random.Random) -> None:
    """By section 3.10, each team that has opposed proposes, and the reverse."""
    won = _decision(proposition=29, opposition=28)
    lost = _decision(proposition=28, opposition=29)
    first_round = _round(
        Preparation.IMPROMPTU,
        [
            _debate(1, 2, won),
            _debate(3, 4, won),
            _debate(5, 6, lost),
            _debate(7, 8, lost),
        ],
    )

    debates = _draw(_unseeded(8), [first_round], rng, seeded_rounds=0)

    propositions = {debate.positions.team_ids[Side.PROPOSITION] for debate in debates}
    assert propositions == {2, 4, 6, 8}


@given(rng=st.randoms())
def test_team_that_is_not_available_is_not_drawn(rng: random.Random) -> None:
    """Teams 5 and 6 debated in the first round, and take no part in this one."""
    won = _decision(proposition=29, opposition=28)
    first_round = _round(
        Preparation.IMPROMPTU,
        [_debate(1, 2, won), _debate(3, 4, won), _debate(5, 6, won)],
    )

    debates = draw(
        available=[1, 2, 3, 4],
        groups=_unseeded(6),
        schedule=DrawnRoundByRound(seeded_rounds=0),
        preparation=Preparation.IMPROMPTU,
        earlier_rounds=[first_round],
        later_rounds=[],
        ballot_count=BallotCount.EVERY_BALLOT,
        rng=rng,
    )

    assert [set(debate.positions.team_ids.values()) for debate in debates] == [
        {1, 3},
        {2, 4},
    ]


@given(rng=st.randoms())
def test_team_whose_opponents_ranked_lowest_is_pulled_up(rng: random.Random) -> None:
    """By section 3.7, team 6 meets a winner, as it lost to the one ranked lowest.

    That leaves the other two losers to meet each other.
    """
    first_round = _round(
        Preparation.IMPROMPTU,
        [
            _debate(1, 2, _decision(proposition=32, opposition=24)),
            _debate(3, 4, _decision(proposition=31, opposition=28)),
            _debate(5, 6, _decision(proposition=30, opposition=26)),
        ],
    )

    debates = _draw(_unseeded(6), [first_round], rng, seeded_rounds=0)

    assert {2, 4} in [set(debate.positions.team_ids.values()) for debate in debates]


@pytest.mark.parametrize(
    ("team_3_against_4", "opponent_id"),
    [
        pytest.param(
            _decision(proposition=29, opposition=28),
            8,
            id="result as entered",
        ),
        pytest.param(
            _decision(proposition=28, opposition=29),
            7,
            id="corrected result",
        ),
    ],
)
@given(rng=st.randoms())
def test_team_is_not_pulled_up_twice_if_another_can_be(
    team_3_against_4: PanelDecision,
    opponent_id: int,
    rng: random.Random,
) -> None:
    """By section 3.6, team 1, which has always won, meets a team not yet pulled up.

    Teams 7 and 8 have won twice each, against teams 3 and 4. The one that was pulled
    up is the one that met the winner between those two in the second round.
    """
    won = _decision(proposition=29, opposition=28)
    lost = _decision(proposition=28, opposition=29)
    earlier_rounds = [
        _round(
            Preparation.IMPROMPTU,
            [
                _debate(1, 2, won),
                _debate(3, 4, team_3_against_4),
                _debate(5, 7, won),
                _debate(6, 8, won),
            ],
        ),
        _round(
            Preparation.IMPROMPTU,
            [
                _debate(5, 1, lost),
                _debate(6, 2, lost),
                _debate(7, 3, won),
                _debate(8, 4, won),
            ],
        ),
        _round(
            Preparation.IMPROMPTU,
            [
                _debate(1, 6, won),
                _debate(2, 5, won),
                _debate(4, 7, lost),
                _debate(3, 8, lost),
            ],
        ),
    ]

    of_team_1, _ = draw(
        available=[1, 2, 7, 8],
        groups=_unseeded(8),
        schedule=DrawnRoundByRound(seeded_rounds=0),
        preparation=Preparation.IMPROMPTU,
        earlier_rounds=earlier_rounds,
        later_rounds=[],
        ballot_count=BallotCount.EVERY_BALLOT,
        rng=rng,
    )

    assert set(of_team_1.positions.team_ids.values()) == {1, opponent_id}


@given(rng=st.randoms())
def test_team_gets_the_side_that_it_has_had_less(rng: random.Random) -> None:
    """By section 3.10, team 4 proposes against team 1, which has proposed twice."""
    won = _decision(proposition=29, opposition=28)
    earlier_rounds = [
        _round(
            Preparation.IMPROMPTU,
            [_debate(1, 2, won), _debate(3, 4, won)],
        ),
        _round(
            Preparation.IMPROMPTU,
            [_debate(1, 3, won), _debate(4, 2, won)],
        ),
    ]

    debates = _draw(_unseeded(4), earlier_rounds, rng, seeded_rounds=0)

    assert [debate.positions for debate in debates] == [
        TeamPositions.in_order(Side, [4, 1]),
        TeamPositions.in_order(Side, [2, 3]),
    ]


@pytest.mark.parametrize(
    ("later_rounds", "opponent_id"),
    [
        pytest.param([Preparation.IMPROMPTU], 2, id="before another round"),
        pytest.param([], 7, id="in the last round"),
    ],
)
@given(rng=st.randoms())
def test_team_leaves_its_bracket_if_its_sides_could_not_be_evened_out_later(
    later_rounds: list[Preparation],
    opponent_id: int,
    rng: random.Random,
) -> None:
    """By section 3.10, a team can be one debate from even sides, as with 5-3 of 8.

    Teams 1 and 2 have both won three times, and proposed each time. Meeting now means
    that one of them has 4-0 of 4 rounds, or 4-1 at best of 5.
    """
    won = _decision(proposition=29, opposition=28)
    lost = _decision(proposition=28, opposition=29)
    earlier_rounds = [
        _round(
            Preparation.IMPROMPTU,
            [
                _debate(1, 3, won),
                _debate(2, 4, won),
                _debate(5, 6, won),
                _debate(7, 8, won),
            ],
        ),
        _round(
            Preparation.IMPROMPTU,
            [
                _debate(1, 4, won),
                _debate(2, 3, won),
                _debate(8, 5, lost),
                _debate(6, 7, won),
            ],
        ),
        _round(
            Preparation.IMPROMPTU,
            [
                _debate(1, 5, won),
                _debate(2, 6, won),
                _debate(4, 7, lost),
                _debate(3, 8, lost),
            ],
        ),
    ]

    of_team_1, *_ = _draw(
        _unseeded(8),
        earlier_rounds,
        rng,
        seeded_rounds=0,
        later_rounds=later_rounds,
    )

    assert set(of_team_1.positions.team_ids.values()) == {1, opponent_id}


@given(rng=st.randoms())
def test_sides_are_evened_out_within_the_impromptu_rounds(rng: random.Random) -> None:
    """By section 3.11, team 1 proposes, as only its prepared debate was on that side.

    Teams 1 and 4 have each had both sides over all the rounds.
    """
    won = _decision(proposition=29, opposition=28)
    earlier_rounds = [
        _round(
            Preparation.PREPARED,
            [_debate(1, 2, won), _debate(3, 4, won)],
        ),
        _round(
            Preparation.IMPROMPTU,
            [_debate(3, 1, won), _debate(4, 2, won)],
        ),
    ]

    debates = _draw(
        _unseeded(4),
        earlier_rounds,
        rng,
        seeded_rounds=0,
        preparation=Preparation.IMPROMPTU,
    )

    assert debates[0].positions == TeamPositions.in_order(Side, [1, 4])


@pytest.mark.parametrize(
    "debates",
    [
        pytest.param([], id="not drawn"),
        pytest.param(
            [PreliminaryDebate(positions=TeamPositions.in_order(Side, [1, 2]))],
            id="without a result",
        ),
    ],
)
def test_power_pairing_needs_the_results_of_the_round_before(
    debates: list[PreliminaryDebate],
) -> None:
    round_before = _round(Preparation.IMPROMPTU, debates)

    with pytest.raises(TabbitRoundUnfinishedError):
        _draw(_unseeded(2), [round_before], random.Random(1), seeded_rounds=0)


def test_odd_number_of_teams_cannot_be_drawn() -> None:
    """By section 4.1, the tournament needs a swing team."""
    with pytest.raises(TabbitTeamCountError):
        _draw(_unseeded(3), [], random.Random(1), seeded_rounds=2)


def test_seeded_round_needs_a_group_for_every_team_or_none() -> None:
    """Nobody knows who team 2 should meet."""
    groups = {1: SeedingGroup.A, 2: SeedingGroup.UNSEEDED}

    with pytest.raises(TabbitTeamsUnseededError) as exc_info:
        _draw(groups, [], random.Random(1), seeded_rounds=2)

    assert exc_info.value.team_ids == [2]
