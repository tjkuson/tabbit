import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.formats.australs import BallotSet
from tabbit.debating.formats.australs import MarkingScale
from tabbit.debating.formats.australs import PanelDecision
from tabbit.debating.formats.australs import PreliminaryDebate
from tabbit.debating.formats.australs import PullUp
from tabbit.debating.formats.australs import Regulations
from tabbit.debating.formats.australs import Side
from tabbit.debating.formats.australs import Tab
from tabbit.debating.formats.australs import TeamMarks
from tabbit.debating.formats.australs import TeamRanking
from tabbit.debating.formats.australs import TeamSpeakers
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.teams import Entrant
from tabbit.debating.teams import NoInstitution
from tabbit.debating.turnout import TabbitTeamCountError


def _debate(
    affirmative: tuple[int, int], negative: tuple[int, int]
) -> PreliminaryDebate:
    """Give a debate by the ID of each team, and what its first speech got."""
    average = Fraction(75)
    marks = [
        TeamMarks(substantive=(Fraction(first), average, average), reply=Fraction(37))
        for _, first in (affirmative, negative)
    ]
    ballot = JudgeBallot(ByPosition.in_order(Side, marks))
    speakers = TeamSpeakers(substantive=(1, 2, 3), reply=1)
    return PreliminaryDebate(
        positions=TeamPositions.in_order(Side, [affirmative[0], negative[0]]),
        marking=MarkingScale.usual(),
        outcome=PanelDecision(
            BallotSet(
                speakers=ByPosition.in_order(Side, [speakers, speakers]),
                ballots=PanelBallots(frozendict({JudgeId(1): ballot})),
            ),
        ),
    )


def _draw(
    team_count: int,
    earlier_rounds: Sequence[Collection[PreliminaryDebate]],
    rng: random.Random,
    *,
    institution_ids: Mapping[int, int] = frozendict(),
    pull_up: PullUp = PullUp.BEST_TEAM,
    team_ranking: TeamRanking = TeamRanking.WINS,
) -> list[PreliminaryDebate]:
    team_ids = range(1, team_count + 1)
    rounds = [
        PreliminaryRound(
            id=number,
            preparation=Preparation.IMPROMPTU,
            debates={DebateId(id_): debate for id_, debate in enumerate(debates)},
        )
        for number, debates in enumerate([*earlier_rounds, []], start=1)
    ]
    tab = Tab(
        entrants={
            team_id: Entrant(
                institution_id=institution_ids.get(team_id, NoInstitution),
            )
            for team_id in team_ids
        },
        rounds=rounds,
        regulations=Regulations(pull_up=pull_up, team_ranking=team_ranking),
    )
    return tab.draw_round(len(earlier_rounds), team_ids, rng)


def _pairs(debates: Collection[PreliminaryDebate]) -> list[set[int]]:
    return [set(debate.positions.team_ids.values()) for debate in debates]


@given(rng=st.randoms())
def test_first_round_keeps_teams_from_the_same_institution_apart(
    rng: random.Random,
) -> None:
    debates = _draw(4, [], rng, institution_ids={1: 9, 2: 9, 3: 8, 4: 8})

    assert {1, 2} not in _pairs(debates)


@given(rng=st.randoms())
def test_top_half_of_a_bracket_meets_the_bottom_half(rng: random.Random) -> None:
    """Teams 1 to 4 won, and each of the others got fewer points than the one before."""
    first_round = [
        _debate((1, 80), (5, 76)),
        _debate((2, 79), (6, 75)),
        _debate((3, 78), (7, 74)),
        _debate((4, 77), (8, 73)),
    ]

    debates = _draw(8, [first_round], rng)

    assert _pairs(debates) == [{1, 3}, {2, 4}, {5, 7}, {6, 8}]


@pytest.mark.parametrize(
    ("institution_ids", "pairs"),
    [
        pytest.param({1: 9, 3: 9}, [{1, 4}, {2, 3}], id="same institution"),
        pytest.param(
            {1: 9, 3: 9, 4: 9},
            [{1, 3}, {2, 4}],
            id="swapping would not help",
        ),
    ],
)
@given(rng=st.randoms())
def test_debates_next_to_each_other_swap_teams_to_avoid_a_clash(
    institution_ids: dict[int, int],
    pairs: list[set[int]],
    rng: random.Random,
) -> None:
    first_round = [
        _debate((1, 80), (5, 76)),
        _debate((2, 79), (6, 75)),
        _debate((3, 78), (7, 74)),
        _debate((4, 77), (8, 73)),
    ]

    debates = _draw(8, [first_round], rng, institution_ids=institution_ids)

    assert _pairs(debates)[:2] == pairs


@given(rng=st.randoms())
def test_a_rematch_is_worse_than_a_debate_within_an_institution(
    rng: random.Random,
) -> None:
    """Every team has won once. In order of points, they are teams 1, 4, 2, and 3."""
    earlier_rounds = [
        [_debate((1, 80), (2, 74)), _debate((3, 76), (4, 75))],
        [_debate((4, 78), (1, 77)), _debate((2, 76), (3, 70))],
    ]

    debates = _draw(4, earlier_rounds, rng, institution_ids={1: 9, 3: 9})

    assert _pairs(debates) == [{1, 3}, {2, 4}]


@pytest.mark.parametrize(
    ("institution_ids", "pairs"),
    [
        pytest.param({}, [{1, 2}, {3, 4}, {5, 6}], id="best team below"),
        pytest.param({3: 9, 4: 9}, [{1, 2}, {3, 5}, {4, 6}], id="next team below"),
        pytest.param(
            {3: 9, 4: 9, 5: 9},
            [{1, 3}, {2, 4}, {5, 6}],
            id="next team above",
        ),
        pytest.param(
            {2: 9, 3: 9, 4: 9, 5: 9},
            [{1, 2}, {3, 4}, {5, 6}],
            id="no way round the clash",
        ),
    ],
)
@given(rng=st.randoms())
def test_last_team_of_an_odd_bracket_meets_one_that_is_pulled_up(
    institution_ids: dict[int, int],
    pairs: list[set[int]],
    rng: random.Random,
) -> None:
    """Teams 1 to 3 won the first round."""
    first_round = [
        _debate((1, 80), (4, 77)),
        _debate((2, 79), (5, 76)),
        _debate((3, 78), (6, 75)),
    ]

    debates = _draw(6, [first_round], rng, institution_ids=institution_ids)

    assert _pairs(debates) == pairs


@given(rng=st.randoms())
def test_team_is_not_pulled_up_for_a_rematch_if_it_can_be_avoided(
    rng: random.Random,
) -> None:
    """Team 3 beat team 4. The other choices are from the same institution."""
    first_round = [
        _debate((1, 80), (5, 76)),
        _debate((2, 79), (6, 75)),
        _debate((3, 78), (4, 77)),
    ]

    debates = _draw(
        6,
        [first_round],
        rng,
        institution_ids={3: 9, 5: 9, 2: 8, 4: 8},
    )

    assert _pairs(debates) == [{1, 2}, {3, 5}, {4, 6}]


@pytest.mark.parametrize(
    ("team_ranking", "opponent_id"),
    [
        pytest.param(TeamRanking.WINS, 1, id="wins"),
        pytest.param(TeamRanking.WIN_RATIO, 4, id="win ratio"),
    ],
)
@given(rng=st.randoms())
def test_brackets_are_of_whatever_ranks_the_teams(
    team_ranking: TeamRanking,
    opponent_id: int,
    rng: random.Random,
) -> None:
    """Team 1 won two of its three debates. Teams 2 and 4 won the only one they had."""
    earlier_rounds = [
        [_debate((1, 80), (5, 70))],
        [_debate((1, 80), (6, 70))],
        [_debate((4, 80), (1, 70)), _debate((2, 79), (3, 70))],
    ]

    debates = _draw(6, earlier_rounds, rng, team_ranking=team_ranking)

    assert {2, opponent_id} in _pairs(debates)


@pytest.mark.parametrize(
    ("pull_up", "opponent_id"),
    [
        pytest.param(PullUp.BEST_TEAM, 5, id="best team"),
        pytest.param(PullUp.LEAST_PULLED_UP, 4, id="least pulled up"),
    ],
)
@given(rng=st.randoms())
def test_tournament_chooses_who_is_pulled_up(
    pull_up: PullUp,
    opponent_id: int,
    rng: random.Random,
) -> None:
    """Teams 2 to 5 have a win each. Team 5 is the best of them, and team 4 is next.

    Team 5 was pulled up in the second round. Only team 1 has won twice.
    """
    earlier_rounds = [
        [
            _debate((1, 80), (6, 70)),
            _debate((2, 79), (5, 78)),
            _debate((3, 78), (4, 77)),
        ],
        [
            _debate((1, 80), (2, 70)),
            _debate((5, 80), (3, 70)),
            _debate((4, 78), (6, 70)),
        ],
    ]

    of_team_1, *_ = _draw(6, earlier_rounds, rng, pull_up=pull_up)

    assert _pairs([of_team_1]) == [{1, opponent_id}]


@given(rng=st.randoms())
def test_team_that_has_been_affirmative_less_often_is_affirmative(
    rng: random.Random,
) -> None:
    first_round = [_debate((1, 80), (2, 70)), _debate((4, 71), (3, 79))]

    debates = _draw(4, [first_round], rng)

    assert [debate.positions for debate in debates] == [
        TeamPositions.in_order(Side, [3, 1]),
        TeamPositions.in_order(Side, [2, 4]),
    ]


@pytest.mark.parametrize(
    "debates",
    [
        pytest.param([], id="not drawn"),
        pytest.param(
            [
                PreliminaryDebate(
                    positions=TeamPositions.in_order(Side, [1, 2]),
                    marking=MarkingScale.usual(),
                ),
            ],
            id="without a result",
        ),
    ],
)
def test_draw_needs_the_results_of_the_round_before(
    debates: list[PreliminaryDebate],
) -> None:
    with pytest.raises(TabbitRoundUnfinishedError):
        _draw(2, [debates], random.Random(1))


def test_odd_number_of_teams_cannot_be_drawn() -> None:
    with pytest.raises(TabbitTeamCountError):
        _draw(3, [], random.Random(1))
