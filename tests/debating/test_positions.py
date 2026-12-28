import pytest

from tabbit.debating.positions import TabbitDebateError
from tabbit.debating.positions import TeamPositions
from tabbit.debating.wsdc import Side


def test_debate_needs_a_team_in_every_position() -> None:
    with pytest.raises(TabbitDebateError):
        TeamPositions(Side, frozendict({Side.PROPOSITION: 1}))


def test_team_cannot_debate_itself() -> None:
    with pytest.raises(TabbitDebateError):
        TeamPositions.in_order(Side, [1, 1])
