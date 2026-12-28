import pytest

from tabbit.debating.elimination import Bracket
from tabbit.debating.elimination import BracketKind
from tabbit.debating.elimination import SeededDebate
from tabbit.debating.elimination import SeededRound
from tabbit.debating.elimination import TabbitBreakSizeError


def test_break_of_48_is_drawn_as_the_wudc_constitution_gives_it() -> None:
    """By section 39, seeds 17 to 48 debate first, and the rest meet who advances."""
    assert Bracket.of(BracketKind.TWO_OF_FOUR, 48).rounds == [
        SeededRound(
            debates=[
                SeededDebate(seeds=[17, 32, 33, 48], advancing_from=[]),
                SeededDebate(seeds=[18, 31, 34, 47], advancing_from=[]),
                SeededDebate(seeds=[19, 30, 35, 46], advancing_from=[]),
                SeededDebate(seeds=[20, 29, 36, 45], advancing_from=[]),
                SeededDebate(seeds=[21, 28, 37, 44], advancing_from=[]),
                SeededDebate(seeds=[22, 27, 38, 43], advancing_from=[]),
                SeededDebate(seeds=[23, 26, 39, 42], advancing_from=[]),
                SeededDebate(seeds=[24, 25, 40, 41], advancing_from=[]),
            ],
            advancing_per_debate=2,
        ),
        SeededRound(
            debates=[
                SeededDebate(seeds=[1, 16], advancing_from=[1]),
                SeededDebate(seeds=[2, 15], advancing_from=[2]),
                SeededDebate(seeds=[3, 14], advancing_from=[3]),
                SeededDebate(seeds=[4, 13], advancing_from=[4]),
                SeededDebate(seeds=[5, 12], advancing_from=[5]),
                SeededDebate(seeds=[6, 11], advancing_from=[6]),
                SeededDebate(seeds=[7, 10], advancing_from=[7]),
                SeededDebate(seeds=[8, 9], advancing_from=[8]),
            ],
            advancing_per_debate=2,
        ),
        SeededRound(
            debates=[
                SeededDebate(seeds=[], advancing_from=[1, 8]),
                SeededDebate(seeds=[], advancing_from=[2, 7]),
                SeededDebate(seeds=[], advancing_from=[3, 6]),
                SeededDebate(seeds=[], advancing_from=[4, 5]),
            ],
            advancing_per_debate=2,
        ),
        SeededRound(
            debates=[
                SeededDebate(seeds=[], advancing_from=[1, 4]),
                SeededDebate(seeds=[], advancing_from=[2, 3]),
            ],
            advancing_per_debate=2,
        ),
        SeededRound(
            debates=[SeededDebate(seeds=[], advancing_from=[1, 2])],
            advancing_per_debate=1,
        ),
    ]


def test_break_of_16_has_every_team_in_its_first_round() -> None:
    """These are the quarter-finals that section 40 of the WUDC constitution gives."""
    rounds = Bracket.of(BracketKind.TWO_OF_FOUR, 16).rounds

    assert rounds[0].debates == [
        SeededDebate(seeds=[1, 8, 9, 16], advancing_from=[]),
        SeededDebate(seeds=[2, 7, 10, 15], advancing_from=[]),
        SeededDebate(seeds=[3, 6, 11, 14], advancing_from=[]),
        SeededDebate(seeds=[4, 5, 12, 13], advancing_from=[]),
    ]


@pytest.mark.parametrize(
    ("kind", "size"),
    [
        pytest.param(BracketKind.TWO_OF_FOUR, 20, id="two of four advance"),
        pytest.param(BracketKind.ONE_OF_TWO, 1, id="one of two advances"),
    ],
)
def test_break_of_a_size_that_cannot_be_drawn_is_refused(
    kind: BracketKind,
    size: int,
) -> None:
    """A break where two teams of four advance doubles from four, or has half as many again."""
    with pytest.raises(TabbitBreakSizeError):
        Bracket.of(kind, size)


def test_break_of_24_is_drawn_as_the_wsdc_rules_give_it() -> None:
    """By rule 7.5, the best eight teams wait for the octo-finals.

    The first seed then meets whoever wins the debate between seeds 16 and 17.
    """
    first_round, second_round, *_ = Bracket.of(BracketKind.ONE_OF_TWO, 24).rounds

    assert first_round == SeededRound(
        debates=[
            SeededDebate(seeds=[9, 24], advancing_from=[]),
            SeededDebate(seeds=[10, 23], advancing_from=[]),
            SeededDebate(seeds=[11, 22], advancing_from=[]),
            SeededDebate(seeds=[12, 21], advancing_from=[]),
            SeededDebate(seeds=[13, 20], advancing_from=[]),
            SeededDebate(seeds=[14, 19], advancing_from=[]),
            SeededDebate(seeds=[15, 18], advancing_from=[]),
            SeededDebate(seeds=[16, 17], advancing_from=[]),
        ],
        advancing_per_debate=1,
    )
    assert second_round == SeededRound(
        debates=[
            SeededDebate(seeds=[1], advancing_from=[8]),
            SeededDebate(seeds=[2], advancing_from=[7]),
            SeededDebate(seeds=[3], advancing_from=[6]),
            SeededDebate(seeds=[4], advancing_from=[5]),
            SeededDebate(seeds=[5], advancing_from=[4]),
            SeededDebate(seeds=[6], advancing_from=[3]),
            SeededDebate(seeds=[7], advancing_from=[2]),
            SeededDebate(seeds=[8], advancing_from=[1]),
        ],
        advancing_per_debate=1,
    )


def test_break_of_5_has_one_debate_before_its_semi_finals() -> None:
    """Seeds 2 and 3 both miss it, and meet in a semi-final."""
    first_round, semi_finals, _ = Bracket.of(BracketKind.ONE_OF_TWO, 5).rounds

    assert first_round.debates == [SeededDebate(seeds=[4, 5], advancing_from=[])]
    assert semi_finals.debates == [
        SeededDebate(seeds=[1], advancing_from=[1]),
        SeededDebate(seeds=[2, 3], advancing_from=[]),
    ]
