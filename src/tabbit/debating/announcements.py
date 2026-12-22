"""The rules for what people have been told about a round's draw."""

from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating.judges import JudgeId
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import Place
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced
from tabbit.debating.rounds import TabbitOtherDrawError


@final
@dataclass(frozen=True, slots=True)
class MovedDebate:
    """A debate still to be held that is not in the room announced for it."""

    debate_id: DebateId
    announced_room_name: str
    room_name: str


@final
@dataclass(frozen=True, slots=True)
class MovedJudge:
    """A judge who is not where they were announced.

    The debate that they left, or the one that they joined, is still to be held.
    """

    judge_id: JudgeId
    announced_place: Place
    place: Place


@final
@dataclass(frozen=True, slots=True)
class Changes:
    """What people have to be told to know a draw as it is, each list in order of ID."""

    moved_debates: Sequence[MovedDebate]
    moved_judges: Sequence[MovedJudge]


@final
@dataclass(frozen=True, slots=True)
class Unannounced:
    """What a draw is until people are told about it."""


@final
@dataclass(frozen=True, slots=True)
class Announcement:
    """Where a draw's debates and judges are, as people are told.

    A room is given by its name, which is what people go by. A room that is renamed
    is another room to them. A team or a judge that is renamed is still the same
    one, so their names are no part of this.
    """

    room_names: Mapping[DebateId, str]
    seats: Mapping[JudgeId, Seat]

    def place(self, judge_id: JudgeId) -> Place:
        return self.seats.get(judge_id, Unplaced())

    def judges_on(self, debate_id: DebateId) -> list[JudgeId]:
        """List the judges on a debate, in order of ID."""
        return sorted(
            judge_id
            for judge_id, seat in self.seats.items()
            if seat.debate_id == debate_id
        )

    def changes_to(self, now: Announcement, held: Collection[DebateId]) -> Changes:
        """List what people have to be told for them to know the draw as it is now.

        A debate that has been held is over, so nobody has to be told about it.

        Raises:
            TabbitOtherDrawError: If the two do not give the same debates.
        """
        if self.room_names.keys() != now.room_names.keys():
            raise TabbitOtherDrawError

        moved_debates = [
            MovedDebate(
                debate_id=debate_id,
                announced_room_name=self.room_names[debate_id],
                room_name=now.room_names[debate_id],
            )
            for debate_id in sorted(now.room_names)
            if debate_id not in held
            and self.room_names[debate_id] != now.room_names[debate_id]
        ]
        moved_judges = []
        for judge_id in sorted(self.seats.keys() | now.seats.keys()):
            announced_place = self.place(judge_id)
            place = now.place(judge_id)
            if announced_place == place:
                continue
            if _is_to_be_held(announced_place, held) or _is_to_be_held(place, held):
                moved_judge = MovedJudge(
                    judge_id=judge_id,
                    announced_place=announced_place,
                    place=place,
                )
                moved_judges.append(moved_judge)
        return Changes(moved_debates=moved_debates, moved_judges=moved_judges)


def _is_to_be_held(place: Place, held: Collection[DebateId]) -> bool:
    """Say whether a place is on a debate that is still to be held."""
    match place:
        case Seat(debate_id=debate_id):
            return debate_id not in held
        case Unplaced():
            return False
        case _:  # pragma: no cover
            assert_never(place)
