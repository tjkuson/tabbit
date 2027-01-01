import pytest

from tabbit.debating.formats.wsdc import Side
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TabbitDebateError
from tabbit.debating.positions import TeamPositions


def test_debate_needs_a_team_in_every_position() -> None:
    with pytest.raises(TabbitDebateError):
        TeamPositions(Side, frozendict({Side.PROPOSITION: 1}))


def test_marks_are_for_every_position() -> None:
    with pytest.raises(TabbitDebateError):
        ByPosition(Side, frozendict({Side.PROPOSITION: 75}))


def test_team_cannot_debate_itself() -> None:
    with pytest.raises(TabbitDebateError):
        TeamPositions.in_order(Side, [1, 1])
