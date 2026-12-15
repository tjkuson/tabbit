import pytest

from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import Debate
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import Result
from tabbit.debating.british_parliamentary import Score
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import draw_at_random
from tabbit.debating.british_parliamentary import rank_teams
from tabbit.exceptions import TabbitBallotError
from tabbit.exceptions import TabbitDebateError
from tabbit.exceptions import TabbitTeamCountError


def test_draw_has_every_team_once() -> None:
    """Eight teams fill two debates, with each team in one of them."""
    first, second = draw_at_random([1, 2, 3, 4, 5, 6, 7, 8])

    drawn = [*first.team_ids.values(), *second.team_ids.values()]
    assert sorted(drawn) == [1, 2, 3, 4, 5, 6, 7, 8]


def test_debate_needs_every_position() -> None:
    """A debate without a team in one of the positions is refused."""
    with pytest.raises(TabbitDebateError, match="every position"):
        Debate(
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
        Debate(
            team_ids=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                    DebatePosition.CLOSING_OPPOSITION: 1,
                },
            ),
        )


@pytest.mark.parametrize("team_ids", [[], [1, 2, 3], [1, 2, 3, 4, 5]])
def test_draw_must_fill_every_debate(team_ids: list[int]) -> None:
    """Teams are not drawn when some debates would be short of teams."""
    with pytest.raises(TabbitTeamCountError):
        draw_at_random(team_ids)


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
    """Two teams with the same total could not be ranked."""
    with pytest.raises(TabbitBallotError, match="same total points"):
        Ballot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 71)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                    DebatePosition.CLOSING_OPPOSITION: (Speech(7, 77), Speech(8, 77)),
                },
            ),
        )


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
    first_debate = Debate(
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
    second_debate = Debate(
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
