import itertools
import random

import pytest

from tabbit.debating.debates import DebateId
from tabbit.debating.rooms import PlacedDebate
from tabbit.debating.rooms import RoomAllocation
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rooms import give_out_rooms
from tabbit.debating.rounds import DebateStatus


def test_first_rooms_are_given_out_in_any_order() -> None:
    """Any debate can be in any of the first rooms, and none is in a later one."""
    ways = {
        tuple(give_out_rooms(3, [10, 20, 30, 40], random.Random(seed)))
        for seed in range(100)
    }

    assert ways == set(itertools.permutations([10, 20, 30]))


def test_debates_that_lose_their_rooms_get_the_first_spare_ones() -> None:
    """Debate 4 was already in a room that is not available, so it is left there."""
    debates = {
        DebateId(1): PlacedDebate(room_id=10, status=DebateStatus.TO_BE_HELD),
        DebateId(2): PlacedDebate(room_id=20, status=DebateStatus.TO_BE_HELD),
        DebateId(3): PlacedDebate(room_id=30, status=DebateStatus.TO_BE_HELD),
        DebateId(4): PlacedDebate(room_id=70, status=DebateStatus.TO_BE_HELD),
    }

    allocation = RoomAllocation(available=[60, 20, 50, 40], debates=debates)
    new_rooms = allocation.replace_lost_rooms([DebateId(1), DebateId(2), DebateId(3)])

    assert new_rooms == {1: 60, 3: 50}


def test_shortage_counts_the_debates_left_without_a_room() -> None:
    """Spare rooms are taken into account, but used ones are not."""
    debates = {
        DebateId(1): PlacedDebate(room_id=10, status=DebateStatus.TO_BE_HELD),
        DebateId(2): PlacedDebate(room_id=20, status=DebateStatus.TO_BE_HELD),
        DebateId(3): PlacedDebate(room_id=30, status=DebateStatus.TO_BE_HELD),
    }
    allocation = RoomAllocation(available=[30, 40], debates=debates)

    with pytest.raises(TabbitRoomShortageError) as exc_info:
        allocation.replace_lost_rooms([DebateId(1), DebateId(2), DebateId(3)])

    assert exc_info.value.missing_rooms == 1


def test_debate_that_loses_its_room_swaps_with_a_forfeited_one() -> None:
    """Debate 2 is not held, so it can have the room that nobody can use."""
    debates = {
        DebateId(1): PlacedDebate(room_id=10, status=DebateStatus.TO_BE_HELD),
        DebateId(2): PlacedDebate(room_id=20, status=DebateStatus.FORFEITED),
    }
    allocation = RoomAllocation(available=[20], debates=debates)

    assert allocation.replace_lost_rooms([DebateId(1)]) == {1: 20, 2: 10}
