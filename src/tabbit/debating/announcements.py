from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.debates import AnyPosition
from tabbit.debating.debates import DebateId
from tabbit.debating.debates import TeamPositions
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import Place
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced
from tabbit.debating.positions import BracketPlace
from tabbit.debating.rounds import TabbitOtherDrawError

DeletedTeam = sentinel("DeletedTeam")


@final
@dataclass(frozen=True, slots=True)
class AnnouncedDebate:
    """Where a debate is, and who is in it and judges it, as people were told.

    A room is given by its name, which is what people go by. A room that is renamed is
    another room to them. A team can have been deleted since.
    """

    room_name: str
    team_ids: Mapping[AnyPosition, int | DeletedTeam]
    judge_roles: Mapping[JudgeId, JudgeRole]


@final
@dataclass(frozen=True, slots=True)
class DrawnDebate:
    """Where a debate is, and who is in it and judges it, as it is drawn."""

    room_name: str
    positions: TeamPositions
    judge_roles: Mapping[JudgeId, JudgeRole]

    def to_announced(self) -> AnnouncedDebate:
        return AnnouncedDebate(
            room_name=self.room_name,
            team_ids={**self.positions.team_ids},
            judge_roles=self.judge_roles,
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Draw:
    """The debates in a round, by what has become of them."""

    to_be_held: Mapping[DebateId, DrawnDebate]
    held: Mapping[DebateId, DrawnDebate]
    forfeited: Mapping[DebateId, DrawnDebate]

    @property
    def to_attend(self) -> dict[DebateId, DrawnDebate]:
        """The debates that people go to, or went to."""
        return {**self.held, **self.to_be_held}


@final
@dataclass(frozen=True, slots=True)
class ChangedDebate:
    announced: AnnouncedDebate
    now: DrawnDebate

    @property
    def has_moved(self) -> bool:
        return self.announced.room_name != self.now.room_name

    @property
    def has_other_teams(self) -> bool:
        """Whether the teams, or their positions, are not the ones announced.

        If there has been a toss since, the teams heard their sides at the toss.
        """
        announced_team_ids = self.announced.team_ids
        team_ids = self.now.positions.team_ids
        was_before_toss = BracketPlace.HIGHER_PLACE in announced_team_ids
        if was_before_toss and self.now.positions.kind is not BracketPlace:
            return set(announced_team_ids.values()) != set(team_ids.values())
        else:
            return announced_team_ids != team_ids


@final
@dataclass(frozen=True, slots=True)
class SeatInRoom:
    """A judge's seat, and the room that the judge has to go to for it."""

    seat: Seat
    room_name: str


@final
@dataclass(frozen=True, slots=True)
class MovedJudge:
    announced_place: SeatInRoom | Unplaced
    place: SeatInRoom | Unplaced


@final
@dataclass(frozen=True, slots=True)
class Changes:
    """What people have to be told to know a draw as it is, each in order of ID.

    A debate that is changed or unannounced is still to be held, and one that is called
    off has been forfeited since. A judge is listed if the debate that they left, or
    the one that they joined, has not been held.
    """

    changed_debates: Mapping[DebateId, ChangedDebate] = field(default_factory=dict)
    called_off_debates: Mapping[DebateId, ChangedDebate] = field(default_factory=dict)
    unannounced_debates: Mapping[DebateId, DrawnDebate] = field(default_factory=dict)
    moved_judges: Mapping[JudgeId, MovedJudge] = field(default_factory=dict)


@final
@dataclass(frozen=True, slots=True)
class Unannounced:
    pass


@final
@dataclass(frozen=True, slots=True)
class Announcement:
    """What people were told about a draw.

    Nobody has to go to a forfeited debate, so it is left out with its judges.
    """

    debates: Mapping[DebateId, AnnouncedDebate]

    @classmethod
    def of(cls, debates: Mapping[DebateId, DrawnDebate]) -> Self:
        return cls(
            {debate_id: debate.to_announced() for debate_id, debate in debates.items()},
        )

    def changes_to(self, now: Draw) -> Changes:
        """List what people have to be told for them to know the draw as it is now.

        Raises:
            TabbitOtherDrawError: If this gives a debate that is not in the draw.
        """
        if not {*now.to_attend, *now.forfeited}.issuperset(self.debates):
            raise TabbitOtherDrawError

        still_on = self._compare(now.to_be_held)
        return Changes(
            changed_debates={
                debate_id: changed
                for debate_id, changed in still_on.items()
                if changed.has_moved or changed.has_other_teams
            },
            called_off_debates=self._compare(now.forfeited),
            unannounced_debates={
                debate_id: debate
                for debate_id, debate in sorted(now.to_be_held.items())
                if debate_id not in self.debates
            },
            moved_judges=self._list_moved_judges(now),
        )

    def _compare(
        self,
        debates: Mapping[DebateId, DrawnDebate],
    ) -> dict[DebateId, ChangedDebate]:
        """Give what was announced beside what is so now, for debates in both."""
        return {
            debate_id: ChangedDebate(self.debates[debate_id], debate)
            for debate_id, debate in sorted(debates.items())
            if debate_id in self.debates
        }

    def _list_moved_judges(self, now: Draw) -> dict[JudgeId, MovedJudge]:
        announced_seats = _list_seats(self.debates)
        seats = _list_seats(now.to_attend)
        moved_judges = {}
        for judge_id in sorted(announced_seats.keys() | seats.keys()):
            announced_place = announced_seats.get(judge_id, Unplaced())
            place = seats.get(judge_id, Unplaced())
            if announced_place == place:
                continue
            if any(
                _is_still_needed(either, now) for either in (announced_place, place)
            ):
                moved_judges[judge_id] = MovedJudge(
                    announced_place=_find_room(announced_place, self.debates),
                    place=_find_room(place, now.to_attend),
                )
        return moved_judges


def _list_seats(
    debates: Mapping[DebateId, AnnouncedDebate | DrawnDebate],
) -> dict[JudgeId, Seat]:
    return {
        judge_id: Seat(debate_id=debate_id, role=role)
        for debate_id, debate in debates.items()
        for judge_id, role in debate.judge_roles.items()
    }


def _find_room(
    place: Place,
    debates: Mapping[DebateId, AnnouncedDebate | DrawnDebate],
) -> SeatInRoom | Unplaced:
    match place:
        case Seat(debate_id=debate_id):
            return SeatInRoom(seat=place, room_name=debates[debate_id].room_name)
        case Unplaced():
            return place
        case _:  # pragma: no cover
            assert_never(place)


def _is_still_needed(place: Place, now: Draw) -> bool:
    match place:
        case Seat(debate_id=debate_id):
            return debate_id not in now.held
        case Unplaced():
            return False
        case _:  # pragma: no cover
            assert_never(place)
