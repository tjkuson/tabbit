import pytest

from tabbit.debating.formats import Debate
from tabbit.debating.formats import TabbitResultKindError
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import decide
from tabbit.debating.formats import wsdc
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TabbitTeamNotInDebateError
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.roster import Roster
from tabbit.debating.rounds import DrawnInAdvance


@pytest.mark.parametrize(
    "debate",
    [
        pytest.param(
            wsdc.PreliminaryDebate(positions=TeamPositions.in_order(Side, [1, 2])),
            id="WSDC",
        ),
        pytest.param(
            wsdc.EliminationDebateBeforeToss(
                positions=TeamPositions.in_order(BracketPlace, [1, 2]),
            ),
            id="WSDC before the toss",
        ),
        pytest.param(
            wsdc.EliminationDebate(positions=TeamPositions.in_order(Side, [1, 2])),
            id="WSDC elimination",
        ),
        pytest.param(
            australs.PreliminaryDebate(
                positions=TeamPositions.in_order(australs.Side, [1, 2]),
                marking=australs.MarkingScale.usual(),
            ),
            id="Australs",
        ),
        pytest.param(
            australs.EliminationDebateBeforeToss(
                positions=TeamPositions.in_order(BracketPlace, [1, 2]),
            ),
            id="Australs before the toss",
        ),
        pytest.param(
            australs.EliminationDebate(
                positions=TeamPositions.in_order(australs.Side, [1, 2]),
                marking=australs.MarkingScale.usual(),
            ),
            id="Australs elimination",
        ),
        pytest.param(
            british_parliamentary.PreliminaryDebate(
                positions=TeamPositions.in_order(
                    british_parliamentary.Position,
                    [1, 2, 3, 4],
                ),
            ),
            id="another kind of round",
        ),
    ],
)
def test_debate_does_not_take_the_result_of_another_kind(debate: Debate) -> None:
    """The result is for an elimination debate in British Parliamentary."""
    result = british_parliamentary.EliminationResult(
        frozenset({british_parliamentary.Position.OPENING_GOVERNMENT}),
    )

    with pytest.raises(TabbitResultKindError):
        decide(debate, result, Roster(speaker_ids={}, judge_roles={}))


def test_team_from_another_debate_cannot_be_absent() -> None:
    """Both teams would have won."""
    debate = wsdc.PreliminaryDebate(positions=TeamPositions.in_order(Side, [1, 2]))
    walkover = wsdc.Walkover(frozenset({3}))

    with pytest.raises(TabbitTeamNotInDebateError):
        debate.decide(walkover, Roster(speaker_ids={}, judge_roles={}))


def test_debate_that_a_team_withdrew_before_takes_no_result() -> None:
    """It is a forfeit until the team is put back."""
    debate = wsdc.PreliminaryDebate(
        positions=TeamPositions.in_order(Side, [1, 2]),
        outcome=wsdc.Forfeit(frozenset({2}), DrawnInAdvance()),
    )
    walkover = wsdc.Walkover(frozenset({2}))

    with pytest.raises(TabbitTeamWithdrewError):
        debate.decide(walkover, Roster(speaker_ids={}, judge_roles={}))


def test_absent_team_loses_an_elimination_debate_without_a_toss() -> None:
    """The other team has nobody to toss against."""
    debate = wsdc.EliminationDebateBeforeToss(
        positions=TeamPositions.in_order(BracketPlace, [1, 2]),
        outcome=wsdc.Walkover(frozenset({2})),
    )

    assert debate.advancing_team_ids() == [1]


@pytest.mark.parametrize(
    "debate",
    [
        pytest.param(
            british_parliamentary.EliminationDebate(
                positions=TeamPositions.in_order(
                    british_parliamentary.Position,
                    [1, 2, 3, 4],
                ),
                advancing_count=2,
            ),
            id="British Parliamentary",
        ),
        pytest.param(
            australs.EliminationDebateBeforeToss(
                positions=TeamPositions.in_order(BracketPlace, [1, 2]),
            ),
            id="Australs before the toss",
        ),
        pytest.param(
            australs.EliminationDebate(
                positions=TeamPositions.in_order(australs.Side, [1, 2]),
                marking=australs.MarkingScale.usual(),
            ),
            id="Australs",
        ),
    ],
)
def test_nobody_goes_through_before_a_debate_is_decided(
    debate: (
        british_parliamentary.EliminationDebate
        | australs.EliminationDebateBeforeToss
        | australs.EliminationDebate
    ),
) -> None:
    assert debate.advancing_team_ids() == []
