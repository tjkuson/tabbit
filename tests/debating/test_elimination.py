import pytest

from tabbit.debating.elimination import BreakSize
from tabbit.debating.elimination import SeededDebate
from tabbit.debating.elimination import SeededRound
from tabbit.debating.elimination import TabbitBreakSizeError


def test_break_of_48_is_drawn_as_the_wudc_constitution_gives_it() -> None:
    """By section 39, seeds 17 to 48 debate first, and the rest meet who advances."""
    assert BreakSize(48, teams_per_debate=4).rounds() == [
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


def test_best_eight_of_a_break_of_24_miss_its_first_round() -> None:
    """These are the partial octo-finals and the quarter-finals of the EUDC rules."""
    rounds = BreakSize(24, teams_per_debate=4).rounds()

    assert rounds[0].debates == [
        SeededDebate(seeds=[9, 16, 17, 24], advancing_from=[]),
        SeededDebate(seeds=[10, 15, 18, 23], advancing_from=[]),
        SeededDebate(seeds=[11, 14, 19, 22], advancing_from=[]),
        SeededDebate(seeds=[12, 13, 20, 21], advancing_from=[]),
    ]
    assert rounds[1].debates == [
        SeededDebate(seeds=[1, 8], advancing_from=[1]),
        SeededDebate(seeds=[2, 7], advancing_from=[2]),
        SeededDebate(seeds=[3, 6], advancing_from=[3]),
        SeededDebate(seeds=[4, 5], advancing_from=[4]),
    ]


def test_break_of_16_has_every_team_in_its_first_round() -> None:
    """These are the quarter-finals that section 40 of the WUDC constitution gives."""
    rounds = BreakSize(16, teams_per_debate=4).rounds()

    assert rounds[0].debates == [
        SeededDebate(seeds=[1, 8, 9, 16], advancing_from=[]),
        SeededDebate(seeds=[2, 7, 10, 15], advancing_from=[]),
        SeededDebate(seeds=[3, 6, 11, 14], advancing_from=[]),
        SeededDebate(seeds=[4, 5, 12, 13], advancing_from=[]),
    ]


@pytest.mark.parametrize("teams_per_debate", [1, 3])
def test_break_cannot_have_one_team_or_three_in_a_debate(teams_per_debate: int) -> None:
    """A debate has two teams, four, eight, and so on, so that seeds fold in halves."""
    with pytest.raises(TabbitBreakSizeError):
        BreakSize(12, teams_per_debate=teams_per_debate)


@pytest.mark.parametrize(
    ("size", "round_count"),
    [(4, 1), (6, 2), (16, 3), (24, 4), (48, 5)],
)
def test_larger_break_has_more_rounds(size: int, round_count: int) -> None:
    """A round that only some of the teams are in counts as a round."""
    assert len(BreakSize(size, teams_per_debate=4).rounds()) == round_count
