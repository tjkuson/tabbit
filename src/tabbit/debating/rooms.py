import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating.debates import DebateId
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.rounds import TabbitRoundFinishedError
from tabbit.exceptions import TabbitError


@final
class TabbitRoomUnavailableError(TabbitError):
    pass


@final
class TabbitRoomTakenError(TabbitError):
    pass


@final
class TabbitRoomShortageError(TabbitError):
    def __init__(self, missing_rooms: int) -> None:
        super().__init__(f"{missing_rooms} debates would be without a room.")
        self.missing_rooms = missing_rooms


@final
class TabbitDebateHeldError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True)
class PlacedDebate:
    """Where a debate is, which it cannot leave once it has been held."""

    room_id: int
    status: DebateStatus


@final
@dataclass(frozen=True, slots=True)
class RoomAllocation:
    """The rooms that a round can use, in order of use, and where its debates are.

    Rooms are given by their IDs.
    """

    available: Sequence[int]
    debates: Mapping[DebateId, PlacedDebate]

    def spare_rooms(self) -> list[int]:
        used = {debate.room_id for debate in self.debates.values()}
        return [room_id for room_id in self.available if room_id not in used]

    def list_swaps(self, debate_id: DebateId) -> list[DebateId]:
        if self.debates[debate_id].room_id not in self.available:
            return []
        return [
            other_id
            for other_id, other in self.debates.items()
            if other_id != debate_id
            and other.status != DebateStatus.HELD
            and other.room_id in self.available
        ]

    def check_unfinished(self) -> None:
        """Check that the round could still use another room.

        Raises:
            TabbitRoundFinishedError: If every debate in it has been held.
        """
        if {debate.status for debate in self.debates.values()} == {DebateStatus.HELD}:
            raise TabbitRoundFinishedError

    def list_debates_without_rooms(self) -> list[DebateId]:
        """List the debates still to be held in rooms that are not available."""
        return [
            debate_id
            for debate_id, debate in self.debates.items()
            if debate.status == DebateStatus.TO_BE_HELD
            and debate.room_id not in self.available
        ]

    def replace_lost_rooms(
        self,
        debate_ids: Collection[DebateId],
    ) -> dict[DebateId, int]:
        """Find the first spare room for each of these debates that needs one.

        Once there are none, a debate swaps rooms with one that is forfeited.

        Raises:
            TabbitRoomShortageError: If there are too few rooms.
        """
        moving = [
            debate_id
            for debate_id in self.list_debates_without_rooms()
            if debate_id in debate_ids
        ]
        forfeited = {
            debate.room_id: debate_id
            for debate_id, debate in self.debates.items()
            if debate.status == DebateStatus.FORFEITED
        }
        free = [
            *self.spare_rooms(),
            *(room_id for room_id in self.available if room_id in forfeited),
        ]
        if len(free) < len(moving):
            raise TabbitRoomShortageError(len(moving) - len(free))

        new_rooms = {}
        for debate_id, room_id in zip(moving, free, strict=False):
            new_rooms[debate_id] = room_id
            if room_id in forfeited:
                new_rooms[forfeited[room_id]] = self.debates[debate_id].room_id
        return new_rooms

    def check_moves(self, new_rooms: Mapping[DebateId, int]) -> None:
        """Check that debates can move to their new rooms, all at the same time.

        Raises:
            TabbitOtherDrawError: If a debate that would move is not in the round.
            TabbitDebateHeldError: If a debate that would move has been held.
            TabbitRoomUnavailableError: If the round cannot use one of the rooms.
            TabbitRoomTakenError: If two debates would be in the same room.
        """
        if any(debate_id not in self.debates for debate_id in new_rooms):
            raise TabbitOtherDrawError
        if any(
            self.debates[debate_id].status == DebateStatus.HELD
            for debate_id in new_rooms
        ):
            raise TabbitDebateHeldError
        if any(room_id not in self.available for room_id in new_rooms.values()):
            raise TabbitRoomUnavailableError

        rooms_after = [
            new_rooms.get(debate_id, debate.room_id)
            for debate_id, debate in self.debates.items()
        ]
        if len(set(rooms_after)) < len(rooms_after):
            raise TabbitRoomTakenError


def take_first_rooms(debate_count: int, available: Sequence[int]) -> list[int]:
    if len(available) < debate_count:
        raise TabbitRoomShortageError(debate_count - len(available))

    return list(available[:debate_count])


def give_out_rooms(
    debate_count: int,
    available: Sequence[int],
    rng: random.Random,
) -> list[int]:
    """Choose a room for each of a new draw's debates, using the first rooms.

    The choice is random so that the rooms say nothing about which bracket a debate
    is in.

    Raises:
        TabbitRoomShortageError: If there are fewer rooms than debates.
    """
    return rng.sample(take_first_rooms(debate_count, available), debate_count)
