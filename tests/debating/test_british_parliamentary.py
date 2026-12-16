import random
import secrets

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import Debate
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import Result
from tabbit.debating.british_parliamentary import Score
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import TabbitTiedTeamsError
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.debating.british_parliamentary import draw
from tabbit.debating.british_parliamentary import rank_teams
from tabbit.debating.british_parliamentary import team_histories
from tabbit.debating.power_pairing.history import History
from tabbit.exceptions import TabbitBallotError
from tabbit.exceptions import TabbitDebateError
from tabbit.exceptions import TabbitRoundUnfinishedError
from tabbit.exceptions import TabbitTeamCountError


@given(
    teams=st.lists(
        st.builds(
            History,
            team_points=st.integers(0, 3),
            pull_ups=st.integers(0, 1),
            positions=st.dictionaries(
                st.sampled_from(DebatePosition),
                st.integers(1, 2),
            ).map(frozendict),
        ),
        min_size=12,
        max_size=12,
    ),
    rng=st.randoms(),
)
def test_draw_has_every_team_once(
    teams: list[History[DebatePosition]],
    rng: random.Random,
) -> None:
    """Every team is in exactly one debate of a draw, whatever the teams' histories."""
    debates = draw(dict(enumerate(teams)), rng.randrange)

    drawn = [*debate.team_ids.values() for debate in debates]
    assert sorted(drawn) == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]


def test_debate_needs_every_position() -> None:
    """A debate without a team in one of the positions is refused."""
    with pytest.raises(TabbitDebateError, match="every position"):
        UndecidedDebate(
            team_ids=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                },
            ),
        )


def test_team_cannot_debate_itself() -> None:
    """A debate with the same team in two positions is refused."""
    with pytest.raises(TabbitDebateError, match="two positions"):
        UndecidedDebate(
            team_ids=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                    DebatePosition.CLOSING_OPPOSITION: 1,
                },
            ),
        )


def test_only_a_team_in_the_debate_can_be_pulled_up() -> None:
    """A debate that says a team outside it was pulled up is refused."""
    with pytest.raises(TabbitDebateError, match="pulled up"):
        UndecidedDebate(
            team_ids=frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True)),
            pulled_up=frozenset({5}),
        )


@pytest.mark.parametrize("team_count", [0, 3, 5])
def test_draw_must_fill_every_debate(team_count: int) -> None:
    """Teams are not drawn when some debates would be short of teams."""
    histories = {team_id: History() for team_id in range(1, team_count + 1)}

    with pytest.raises(TabbitTeamCountError):
        draw(histories, secrets.randbelow)


def test_teams_pulled_up_least_are_pulled_up_first() -> None:
    """A debate short of teams takes those pulled up least from the points below.

    The draw records them as pulled up, so that the next draw can count them.
    """
    histories = {
        1: History(team_points=3),
        2: History(pull_ups=1),
        3: History(pull_ups=1),
        4: History(pull_ups=1),
        5: History(pull_ups=2),
        6: History(pull_ups=2),
        7: History(pull_ups=2),
        8: History(pull_ups=2),
    }

    first, second = draw(histories, random.Random(0).randrange)

    assert sorted(first.team_ids.values()) == [1, 2, 3, 4]
    assert first.pulled_up == {2, 3, 4}
    assert sorted(second.team_ids.values()) == [5, 6, 7, 8]
    assert second.pulled_up == set()


def test_debates_are_listed_by_their_lowest_team() -> None:
    """Debates are listed by the lowest team ID in each, not by their teams' points.

    An order that followed the points would show which debates have the teams at
    the top.
    """
    histories = {
        1: History(),
        2: History(),
        3: History(),
        4: History(),
        5: History(team_points=3),
        6: History(team_points=3),
        7: History(team_points=3),
        8: History(team_points=3),
    }

    first, second = draw(histories, random.Random(0).randrange)

    assert sorted(first.team_ids.values()) == [1, 2, 3, 4]
    assert sorted(second.team_ids.values()) == [5, 6, 7, 8]


def test_each_choice_is_made_below_the_number_of_ways() -> None:
    """Each random number is asked for below the number of ways to make its choice.

    The pull-ups are chosen first, and then each debate is formed. A number below
    anything but the number of ways would not give each way the same chance.
    """
    histories = {
        1: History(team_points=3),
        2: History(),
        3: History(),
        4: History(),
        5: History(),
        6: History(),
        7: History(),
        8: History(),
    }
    asked: list[int] = []

    def randbelow(count: int) -> int:
        asked.append(count)
        return 0

    draw(histories, randbelow)

    assert asked == [35, 24, 24]


def test_first_number_decides_who_is_pulled_up() -> None:
    """A different number for the first choice pulls up different teams.

    A draw that did not follow its numbers would not be random.
    """
    histories = {
        1: History(team_points=3),
        2: History(),
        3: History(),
        4: History(),
        5: History(),
        6: History(),
        7: History(),
        8: History(),
    }

    def lowest(_count: int) -> int:
        return 0

    def highest(count: int) -> int:
        return count - 1

    lowest_top, _ = draw(histories, lowest)
    highest_top, _ = draw(histories, highest)

    assert lowest_top.pulled_up != highest_top.pulled_up


def test_later_numbers_decide_how_debates_are_formed() -> None:
    """A different number for a bracket forms its debates differently."""
    histories = {1: History(), 2: History(), 3: History(), 4: History()}

    def lowest(_count: int) -> int:
        return 0

    def highest(count: int) -> int:
        return count - 1

    assert draw(histories, lowest) != draw(histories, highest)


def test_history_adds_up_earlier_rounds() -> None:
    """Points and positions are added up, and pull-ups are counted as recorded.

    A pull-up is not worked out again from the points, which a corrected ballot
    can change after the draw.
    """
    og, oo, cg, co = DebatePosition
    ballot = Ballot(
        speeches=frozendict(
            {
                og: (Speech(1, 80), Speech(2, 80)),
                oo: (Speech(3, 75), Speech(4, 75)),
                cg: (Speech(5, 70), Speech(6, 70)),
                co: (Speech(7, 65), Speech(8, 65)),
            },
        ),
    )
    first_round = DecidedDebate(
        team_ids=frozendict({og: 1, oo: 2, cg: 3, co: 4}),
        ballot=ballot,
    )
    second_round = DecidedDebate(
        team_ids=frozendict({og: 4, oo: 3, cg: 2, co: 1}),
        pulled_up=frozenset({4}),
        ballot=ballot,
    )

    histories = team_histories([1, 2, 3, 4], [[second_round], [first_round]])

    assert histories == {
        1: History(team_points=3, pull_ups=0, positions=frozendict({og: 1, co: 1})),
        2: History(team_points=3, pull_ups=0, positions=frozendict({oo: 1, cg: 1})),
        3: History(team_points=3, pull_ups=0, positions=frozendict({cg: 1, oo: 1})),
        4: History(team_points=3, pull_ups=1, positions=frozendict({co: 1, og: 1})),
    }


@pytest.mark.parametrize(
    "debates",
    [
        [],
        [
            DecidedDebate(
                team_ids=frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True)),
                ballot=Ballot(
                    speeches=frozendict(
                        zip(
                            DebatePosition,
                            [
                                (Speech(1, 80), Speech(2, 80)),
                                (Speech(3, 75), Speech(4, 75)),
                                (Speech(5, 70), Speech(6, 70)),
                                (Speech(7, 65), Speech(8, 65)),
                            ],
                            strict=True,
                        ),
                    ),
                ),
            ),
            UndecidedDebate(
                team_ids=frozendict(zip(DebatePosition, [5, 6, 7, 8], strict=True))
            ),
        ],
    ],
    ids=["not drawn", "missing one of two ballots"],
)
def test_unfinished_round_has_no_history(
    debates: list[Debate],
) -> None:
    """Histories are only worked out once every debate in each round is decided."""
    with pytest.raises(TabbitRoundUnfinishedError):
        team_histories(range(1, 9), [debates])


@pytest.mark.parametrize("points", [50, 100])
def test_lowest_and_highest_points_are_allowed(points: int) -> None:
    """A speech can be given exactly 50 or 100 points."""
    assert Speech(speaker_id=1, points=points).points == points


@pytest.mark.parametrize("points", [49, 101])
def test_points_out_of_range_are_refused(points: int) -> None:
    """Points below 50 or above 100 are refused."""
    with pytest.raises(TabbitBallotError, match="from 50 to 100"):
        Speech(speaker_id=1, points=points)


def test_ballot_needs_every_team() -> None:
    """A ballot without one of the teams is refused."""
    with pytest.raises(TabbitBallotError, match="all four teams"):
        Ballot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 79)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                },
            ),
        )


def test_teams_cannot_tie() -> None:
    """Teams with the same total could not be ranked, so every tie is reported."""
    with pytest.raises(TabbitTiedTeamsError) as raised:
        Ballot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 71)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                    DebatePosition.CLOSING_OPPOSITION: (Speech(7, 70), Speech(8, 73)),
                },
            ),
        )

    assert raised.value.ties == [
        [DebatePosition.OPENING_GOVERNMENT, DebatePosition.OPENING_OPPOSITION],
        [DebatePosition.CLOSING_GOVERNMENT, DebatePosition.CLOSING_OPPOSITION],
    ]


def test_points_for_each_place() -> None:
    """First to fourth place are worth 3, 2, 1 and 0 team points."""
    ballot = Ballot(
        speeches=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 79)),
                DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                DebatePosition.CLOSING_OPPOSITION: (Speech(7, 77), Speech(8, 77)),
            },
        ),
    )

    assert ballot.results() == {
        DebatePosition.OPENING_GOVERNMENT: Result(team_points=1, speaker_points=151),
        DebatePosition.OPENING_OPPOSITION: Result(team_points=3, speaker_points=159),
        DebatePosition.CLOSING_GOVERNMENT: Result(team_points=0, speaker_points=143),
        DebatePosition.CLOSING_OPPOSITION: Result(team_points=2, speaker_points=154),
    }


def test_score_adds_up_results() -> None:
    """A score counts firsts and seconds as well as adding up points."""
    score = Score.from_results(
        [
            Result(team_points=3, speaker_points=160),
            Result(team_points=3, speaker_points=158),
            Result(team_points=2, speaker_points=155),
            Result(team_points=0, speaker_points=140),
        ],
    )

    assert score == Score(team_points=8, speaker_points=613, firsts=2, seconds=1)


@pytest.mark.parametrize(
    ("better", "worse"),
    [
        (
            Score(team_points=4, speaker_points=290, firsts=0, seconds=2),
            Score(team_points=3, speaker_points=310, firsts=1, seconds=0),
        ),
        (
            Score(team_points=3, speaker_points=310, firsts=0, seconds=1),
            Score(team_points=3, speaker_points=300, firsts=1, seconds=0),
        ),
        (
            Score(team_points=3, speaker_points=300, firsts=1, seconds=0),
            Score(team_points=3, speaker_points=300, firsts=0, seconds=1),
        ),
        (
            Score(team_points=2, speaker_points=300, firsts=0, seconds=1),
            Score(team_points=2, speaker_points=300, firsts=0, seconds=0),
        ),
    ],
    ids=["team points", "speaker points", "firsts", "seconds"],
)
def test_ties_are_broken_in_order(better: Score, worse: Score) -> None:
    """Each tie-break only matters when the ones before it are level."""
    assert better > worse


def test_level_teams_share_a_rank() -> None:
    """If two teams share first place, the next team is third."""
    ballot = Ballot(
        speeches=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: (Speech(1, 80), Speech(2, 80)),
                DebatePosition.OPENING_OPPOSITION: (Speech(3, 75), Speech(4, 75)),
                DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 70), Speech(6, 70)),
                DebatePosition.CLOSING_OPPOSITION: (Speech(7, 65), Speech(8, 65)),
            },
        ),
    )
    first_debate = DecidedDebate(
        team_ids=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: 1,
                DebatePosition.OPENING_OPPOSITION: 2,
                DebatePosition.CLOSING_GOVERNMENT: 3,
                DebatePosition.CLOSING_OPPOSITION: 4,
            },
        ),
        ballot=ballot,
    )
    second_debate = DecidedDebate(
        team_ids=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: 5,
                DebatePosition.OPENING_OPPOSITION: 6,
                DebatePosition.CLOSING_GOVERNMENT: 7,
                DebatePosition.CLOSING_OPPOSITION: 8,
            },
        ),
        ballot=ballot,
    )

    standings = rank_teams([1, 2, 3, 4, 5, 6, 7, 8], [first_debate, second_debate])

    assert [(team.rank, team.team_id) for team in standings] == [
        (1, 1),
        (1, 5),
        (3, 2),
        (3, 6),
        (5, 3),
        (5, 7),
        (7, 4),
        (7, 8),
    ]
