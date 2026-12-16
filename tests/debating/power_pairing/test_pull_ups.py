import enum

import pytest

from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.power_pairing.history import History
from tabbit.debating.power_pairing.pull_ups import PullUpChoices
from tabbit.debating.power_pairing.seatings import Seatings


class Side(enum.Enum):
    PROPOSITION = "proposition"
    OPPOSITION = "opposition"


def test_tied_teams_that_need_the_same_position_are_not_pulled_up_together() -> None:
    """Tied teams that need the same position are not pulled up together.

    That would have more teams repeat a position than any other choice does, and
    each of the other choices is still made.
    """
    og, oo, cg, co = DebatePosition
    needs_og = frozendict({oo: 1, cg: 1, co: 1})
    needs_oo = frozendict({og: 1, cg: 1, co: 1})
    needs_cg = frozendict({og: 1, oo: 1, co: 1})
    needs_co = frozendict({og: 1, oo: 1, cg: 1})
    choices = PullUpChoices.most_even(
        DebatePosition,
        {
            "Manchester B": History(team_points=6, positions=needs_og),
            "Imperial B": History(team_points=6, positions=needs_og),
            "Manchester A": History(team_points=5, positions=needs_cg),
            "Imperial A": History(team_points=5, positions=needs_cg),
            "Oxford A": History(team_points=5, positions=needs_co),
            "Zagreb A": History(team_points=5, positions=needs_oo),
            "Oxford B": History(team_points=3, positions=needs_co),
            "Zagreb B": History(team_points=1, positions=needs_oo),
        },
    )

    lower_brackets = []
    for index in range(choices.count):
        _, lower = choices.nth(index)
        lower_brackets.append(sorted(lower.allowed))

    assert sorted(lower_brackets) == [
        ["Imperial A", "Manchester A", "Oxford B", "Zagreb B"],
        ["Imperial A", "Oxford A", "Oxford B", "Zagreb B"],
        ["Imperial A", "Oxford B", "Zagreb A", "Zagreb B"],
        ["Manchester A", "Oxford A", "Oxford B", "Zagreb B"],
        ["Manchester A", "Oxford B", "Zagreb A", "Zagreb B"],
    ]


def test_team_pulled_up_must_suit_the_team_that_the_bracket_keeps() -> None:
    """The team pulled up from a bracket limits which team can be pulled up into it.

    The two choices cannot be made apart, because the team that stays has to
    debate the team that arrives.
    """
    proposition, opposition = Side
    needs_proposition = frozendict({opposition: 1})
    needs_opposition = frozendict({proposition: 1})
    choices = PullUpChoices.most_even(
        Side,
        {
            "Manchester A": History(team_points=2),
            "Imperial A": History(team_points=1, positions=needs_opposition),
            "Oxford A": History(team_points=1, positions=needs_proposition),
            "Manchester B": History(positions=needs_proposition),
            "Imperial B": History(positions=needs_opposition),
            "Zagreb A": History(),
        },
    )

    middle_brackets = []
    for index in range(choices.count):
        _, middle, _ = choices.nth(index)
        middle_brackets.append(sorted(middle.allowed))

    assert sorted(middle_brackets) == [
        ["Imperial A", "Manchester B"],
        ["Imperial A", "Zagreb A"],
        ["Imperial B", "Oxford A"],
        ["Oxford A", "Zagreb A"],
    ]


def test_choice_of_who_is_pulled_up_ignores_how_many_seatings_follow() -> None:
    """Each choice of who is pulled up counts once, however many seatings follow it.

    Choosing between whole draws would pull a team up more often for leaving more
    ways to seat its bracket.
    """
    proposition, opposition = Side
    choices = PullUpChoices.most_even(
        Side,
        {
            "Zagreb": History(team_points=1),
            "Manchester": History(),
            "Imperial": History(positions=frozendict({opposition: 1})),
            "Oxford": History(positions=frozendict({proposition: 1})),
        },
    )

    brackets = []
    for index in range(choices.count):
        top, bottom = choices.nth(index)
        top_seatings = Seatings.of(Side, top.allowed)
        bottom_seatings = Seatings.of(Side, bottom.allowed)
        brackets.append(
            (sorted(top.allowed), top_seatings.count, bottom_seatings.count)
        )

    assert sorted(brackets) == [
        (["Imperial", "Zagreb"], 1, 1),
        (["Manchester", "Zagreb"], 2, 1),
        (["Oxford", "Zagreb"], 1, 1),
    ]


@pytest.mark.parametrize("index", [-1, 1])
def test_choice_must_be_numbered_below_the_count(index: int) -> None:
    """A choice has a number from 0 up to the count, and no other number is taken."""
    choices = PullUpChoices.most_even(
        Side,
        {"Manchester": History(), "Imperial": History()},
    )

    with pytest.raises(IndexError):
        choices.nth(index)
