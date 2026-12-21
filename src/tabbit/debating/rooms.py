"""The rules for which room each debate is in."""

import random
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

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
    """Where a debate is. Once it has a ballot, it has been held and cannot move."""

    room_id: int
    has_ballot: bool


@final
@dataclass(frozen=True, slots=True)
class RoomAllocation:
    """The rooms that a round can use, in order of use, and where its debates are.

    Debates and rooms are given by their IDs.
    """

    available: Sequence[int]
    debates: Mapping[int, PlacedDebate]

    def spare_rooms(self) -> list[int]:
        """List the available rooms that have no debate in them."""
        used = {debate.room_id for debate in self.debates.values()}
        return [room_id for room_id in self.available if room_id not in used]

    def replace_lost_rooms(self) -> dict[int, int]:
        """Find the first spare room for each debate whose room is not available.

        Returns:
            The new room of each debate that has to move.

        Raises:
            TabbitRoundFinishedError: If every debate has a ballot.
            TabbitRoomShortageError: If there are too few spare rooms.
        """
        still_to_hold = {
            debate_id: debate
            for debate_id, debate in self.debates.items()
            if not debate.has_ballot
        }
        if len(self.debates) > 0 and len(still_to_hold) == 0:
            raise TabbitRoundFinishedError

        moving = [
            debate_id
            for debate_id, debate in still_to_hold.items()
            if debate.room_id not in self.available
        ]
        spare = self.spare_rooms()
        if len(spare) < len(moving):
            raise TabbitRoomShortageError(len(moving) - len(spare))

        return dict(zip(moving, spare, strict=False))

    def check_moves(self, new_rooms: Mapping[int, int]) -> None:
        """Check that debates can move to their new rooms, all at the same time.

        Raises:
            TabbitOtherDrawError: If a debate that would move is not in the round.
            TabbitDebateHeldError: If a debate that would move has a ballot.
            TabbitRoomUnavailableError: If the round cannot use one of the rooms.
            TabbitRoomTakenError: If two debates would be in the same room.
        """
        if any(debate_id not in self.debates for debate_id in new_rooms):
            raise TabbitOtherDrawError
        if any(self.debates[debate_id].has_ballot for debate_id in new_rooms):
            raise TabbitDebateHeldError
        if any(room_id not in self.available for room_id in new_rooms.values()):
            raise TabbitRoomUnavailableError

        rooms_after = [
            new_rooms.get(debate_id, debate.room_id)
            for debate_id, debate in self.debates.items()
        ]
        if len(set(rooms_after)) < len(rooms_after):
            raise TabbitRoomTakenError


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
    if len(available) < debate_count:
        raise TabbitRoomShortageError(debate_count - len(available))

    return rng.sample(available[:debate_count], debate_count)
