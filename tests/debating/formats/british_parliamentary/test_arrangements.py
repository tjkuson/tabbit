import enum

import pytest

from tabbit.debating.formats.british_parliamentary import Position
from tabbit.debating.formats.british_parliamentary._power_pairing.arrangements import (
    Arrangements,
)
from tabbit.debating.formats.british_parliamentary._power_pairing.history import History
from tabbit.debating.formats.british_parliamentary._power_pairing.pull_ups import (
    PullUpChoices,
)
from tabbit.debating.turnout import TabbitTeamCountError


class Side(enum.Enum):
    PROPOSITION = "proposition"
    OPPOSITION = "opposition"


def test_teams_take_positions_that_they_have_not_had() -> None:
    """A bracket is arranged in each way that gives every team a position new to it."""
    og, oo, cg, co = Position
    choices = PullUpChoices.most_even(
        Position,
        {
            "Manchester": History(positions=frozendict({og: 1})),
            "Imperial": History(positions=frozendict({oo: 1})),
            "Oxford": History(positions=frozendict({cg: 1})),
            "Zagreb": History(positions=frozendict({co: 1})),
        },
    )
    [bracket] = choices.nth(0)
    arrangements = Arrangements.of(Position, bracket.allowed)

    debates = []
    for index in range(arrangements.count):
        [debate] = arrangements.nth(index)
        debates.append(debate)

    assert len(debates) == 9
    assert set(debates) == {
        frozendict({og: "Imperial", oo: "Manchester", cg: "Zagreb", co: "Oxford"}),
        frozendict({og: "Imperial", oo: "Oxford", cg: "Zagreb", co: "Manchester"}),
        frozendict({og: "Imperial", oo: "Zagreb", cg: "Manchester", co: "Oxford"}),
        frozendict({og: "Oxford", oo: "Manchester", cg: "Zagreb", co: "Imperial"}),
        frozendict({og: "Oxford", oo: "Zagreb", cg: "Manchester", co: "Imperial"}),
        frozendict({og: "Oxford", oo: "Zagreb", cg: "Imperial", co: "Manchester"}),
        frozendict({og: "Zagreb", oo: "Manchester", cg: "Imperial", co: "Oxford"}),
        frozendict({og: "Zagreb", oo: "Oxford", cg: "Manchester", co: "Imperial"}),
        frozendict({og: "Zagreb", oo: "Oxford", cg: "Imperial", co: "Manchester"}),
    }


def test_repeat_goes_to_the_team_whose_positions_are_more_even() -> None:
    """Teams that have had it as often are told apart by their other positions."""
    og, oo, cg, co = Position
    choices = PullUpChoices.most_even(
        Position,
        {
            "Manchester": History(positions=frozendict({co: 3})),
            "Imperial": History(positions=frozendict({cg: 1, co: 2})),
            "Oxford": History(positions=frozendict({cg: 2, co: 1})),
            "Zagreb": History(positions=frozendict({oo: 1, cg: 1, co: 1})),
        },
    )
    [bracket] = choices.nth(0)
    arrangements = Arrangements.of(Position, bracket.allowed)

    debates = []
    for index in range(arrangements.count):
        [debate] = arrangements.nth(index)
        debates.append(debate)

    assert len(debates) == 2
    assert set(debates) == {
        frozendict({og: "Imperial", oo: "Oxford", cg: "Manchester", co: "Zagreb"}),
        frozendict({og: "Oxford", oo: "Imperial", cg: "Manchester", co: "Zagreb"}),
    }


def test_bracket_with_two_debates_is_arranged_in_every_most_even_way() -> None:
    """The ways differ in which teams meet, and in who takes which position."""
    proposition, opposition = Side
    choices = PullUpChoices.most_even(
        Side,
        {
            "Manchester": History(positions=frozendict({opposition: 1})),
            "Imperial": History(positions=frozendict({proposition: 1})),
            "Oxford": History(),
            "Zagreb": History(),
        },
    )
    [bracket] = choices.nth(0)
    arrangements = Arrangements.of(Side, bracket.allowed)

    found = [frozenset(arrangements.nth(index)) for index in range(arrangements.count)]

    assert len(found) == 4
    assert set(found) == {
        frozenset(
            {
                frozendict({proposition: "Manchester", opposition: "Imperial"}),
                frozendict({proposition: "Oxford", opposition: "Zagreb"}),
            },
        ),
        frozenset(
            {
                frozendict({proposition: "Manchester", opposition: "Imperial"}),
                frozendict({proposition: "Zagreb", opposition: "Oxford"}),
            },
        ),
        frozenset(
            {
                frozendict({proposition: "Manchester", opposition: "Oxford"}),
                frozendict({proposition: "Zagreb", opposition: "Imperial"}),
            },
        ),
        frozenset(
            {
                frozendict({proposition: "Manchester", opposition: "Zagreb"}),
                frozendict({proposition: "Oxford", opposition: "Imperial"}),
            },
        ),
    }


def test_teams_must_fill_their_debates() -> None:
    """Teams that would leave a debate short are refused, so that none is left out."""
    with pytest.raises(TabbitTeamCountError):
        Arrangements.of(Side, {"Manchester": frozenset(Side)})
