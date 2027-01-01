from collections.abc import Sequence
from fractions import Fraction

import pytest

from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.ballots import TabbitNoCastingVoteError
from tabbit.debating.ballots import TabbitTiedBallotError
from tabbit.debating.formats.australs import Side
from tabbit.debating.formats.australs import TeamMarks
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.debating.results import TabbitResultError


def _ballot(affirmative: int, negative: int) -> JudgeBallot[Side, TeamMarks]:
    """Give a ballot by what the first speech of each side got."""
    average = Fraction(75)
    marks = [
        TeamMarks(substantive=(Fraction(first), average, average), reply=Fraction(37))
        for first in (affirmative, negative)
    ]
    return JudgeBallot(ByPosition.in_order(Side, marks))


def _panel(
    ballots: Sequence[JudgeBallot[Side, TeamMarks]],
) -> PanelBallots[Side, TeamMarks]:
    """Number the judges from 1, in the order of their ballots."""
    by_judge = {JudgeId(number): ballot for number, ballot in enumerate(ballots, 1)}
    return PanelBallots(frozendict(by_judge))


def test_judge_cannot_give_a_draw() -> None:
    with pytest.raises(TabbitTiedBallotError):
        _ballot(75, 75)


def test_casting_vote_only_matters_if_votes_are_level() -> None:
    affirmative, negative = _ballot(76, 75), _ballot(75, 76)

    level = _panel([affirmative, negative])
    outvoted = _panel([affirmative, negative, affirmative])

    assert level.tally(JudgeId(2)).winner == Side.NEGATIVE
    assert outvoted.tally(JudgeId(2)).winner == Side.AFFIRMATIVE


def test_level_votes_need_a_casting_vote() -> None:
    panel = _panel([_ballot(76, 75), _ballot(75, 76)])

    with pytest.raises(TabbitNoCastingVoteError):
        panel.tally(NoCastingVote)


def test_somebody_has_to_give_a_ballot() -> None:
    with pytest.raises(TabbitResultError):
        _panel([])


def test_casting_vote_is_for_a_judge_who_gave_a_ballot() -> None:
    panel = _panel([_ballot(76, 75)])

    with pytest.raises(TabbitResultError):
        panel.tally(JudgeId(2))
