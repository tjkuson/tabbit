import enum

import pytest

from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.power_pairing.history import History
from tabbit.debating.power_pairing.pull_ups import PullUpChoices
from tabbit.debating.power_pairing.seatings import Seatings
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError


class Side(enum.Enum):
    PROPOSITION = "proposition"
    OPPOSITION = "opposition"


def test_teams_take_positions_that_they_have_not_had() -> None:
    """A bracket is seated in each way that gives every team a position new to it."""
    og, oo, cg, co = DebatePosition
    choices = PullUpChoices.most_even(
        DebatePosition,
        {
            "Manchester": History(positions=frozendict({og: 1})),
            "Imperial": History(positions=frozendict({oo: 1})),
            "Oxford": History(positions=frozendict({cg: 1})),
            "Zagreb": History(positions=frozendict({co: 1})),
        },
    )
    [bracket] = choices.nth(0)
    seatings = Seatings.of(DebatePosition, bracket.allowed)

    debates = []
    for index in range(seatings.count):
        [debate] = seatings.nth(index)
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
    """A position that must be repeated goes to a team that it leaves more even.

    Two teams that have had the position equally often are told apart by their
    other positions, so that no team is left much less even than the rest.
    """
    og, oo, cg, co = DebatePosition
    choices = PullUpChoices.most_even(
        DebatePosition,
        {
            "Manchester": History(positions=frozendict({co: 3})),
            "Imperial": History(positions=frozendict({cg: 1, co: 2})),
            "Oxford": History(positions=frozendict({cg: 2, co: 1})),
            "Zagreb": History(positions=frozendict({oo: 1, cg: 1, co: 1})),
        },
    )
    [bracket] = choices.nth(0)
    seatings = Seatings.of(DebatePosition, bracket.allowed)

    debates = []
    for index in range(seatings.count):
        [debate] = seatings.nth(index)
        debates.append(debate)

    assert len(debates) == 2
    assert set(debates) == {
        frozendict({og: "Imperial", oo: "Oxford", cg: "Manchester", co: "Zagreb"}),
        frozendict({og: "Oxford", oo: "Imperial", cg: "Manchester", co: "Zagreb"}),
    }


def test_bracket_with_two_debates_is_seated_in_every_most_even_way() -> None:
    """A bracket with two debates is seated in each way that its teams can meet.

    The ways differ in which teams meet, as well as in the positions of the teams
    that could take any.
    """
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
    seatings = Seatings.of(Side, bracket.allowed)

    seated = [frozenset(seatings.nth(index)) for index in range(seatings.count)]

    assert len(seated) == 4
    assert set(seated) == {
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
        Seatings.of(Side, {"Manchester": frozenset(Side)})
