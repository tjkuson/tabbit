import pytest

from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import Debate
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import draw_at_random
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
