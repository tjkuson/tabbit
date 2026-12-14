import pytest

from tabbit.debating.british_parliamentary import Debate
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import draw_at_random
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
