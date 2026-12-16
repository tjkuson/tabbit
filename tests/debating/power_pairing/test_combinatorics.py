import pytest

from tabbit.debating.power_pairing._combinatorics import Ticket


def test_ticket_cannot_choose_past_the_ways_given() -> None:
    """A number that the options do not reach is an error, not the last option."""
    ticket = Ticket(5, 6)

    with pytest.raises(IndexError):
        ticket.one_of([("opening", 2), ("closing", 3)])
