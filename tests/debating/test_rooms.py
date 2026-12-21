import itertools
import random

import pytest

from tabbit.debating.rooms import PlacedDebate
from tabbit.debating.rooms import RoomAllocation
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rooms import give_out_rooms


def test_first_rooms_are_given_out_in_any_order() -> None:
    """Any debate can be in any of the first rooms, and none is in a later one."""
    ways = {
        tuple(give_out_rooms(3, [10, 20, 30, 40], random.Random(seed)))
        for seed in range(100)
    }

    assert ways == set(itertools.permutations([10, 20, 30]))


def test_debates_that_lose_their_rooms_get_the_first_spare_ones() -> None:
    """Only the debates whose rooms are lost move, and each to a room of its own."""
    debates = {
        1: PlacedDebate(room_id=10, has_ballot=False),
        2: PlacedDebate(room_id=20, has_ballot=False),
        3: PlacedDebate(room_id=30, has_ballot=False),
    }

    allocation = RoomAllocation(available=[60, 20, 50, 40], debates=debates)

    assert allocation.replace_lost_rooms() == {1: 60, 3: 50}


def test_shortage_counts_the_debates_left_without_a_room() -> None:
    """Spare rooms are taken into account, but used ones are not."""
    debates = {
        1: PlacedDebate(room_id=10, has_ballot=False),
        2: PlacedDebate(room_id=20, has_ballot=False),
        3: PlacedDebate(room_id=30, has_ballot=False),
    }
    allocation = RoomAllocation(available=[30, 40], debates=debates)

    with pytest.raises(TabbitRoomShortageError) as exc_info:
        allocation.replace_lost_rooms()

    assert exc_info.value.missing_rooms == 1
