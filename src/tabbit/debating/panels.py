"""The rules for which judges are on each debate."""

import collections
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NewType
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import Reason
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import Speaker
from tabbit.debating.judges import find_conflicts
from tabbit.exceptions import TabbitError
from tabbit.exceptions import TabbitJudgesNotFoundError
from tabbit.exceptions import TabbitOtherDrawError

DebateId = NewType("DebateId", int)


@final
@dataclass(frozen=True, slots=True)
class Seat:
    """A judge's place on the panel of a debate."""

    debate_id: DebateId
    role: JudgeRole

    def is_on_debate_of(self, place: Place) -> bool:
        """Say whether a place is a seat on the same debate as this one."""
        return isinstance(place, Seat) and place.debate_id == self.debate_id


@final
@dataclass(frozen=True, slots=True)
class Unplaced:
    """The place of a judge who is on no debate in the round."""


type Place = Seat | Unplaced


@final
@dataclass(frozen=True, slots=True)
class AcceptedConflict:
    """A conflict that a judge is allowed to sit in spite of.

    It is the conflict as it was when it was accepted. One that has got worse since
    is no longer accepted.
    """

    speaker_id: int
    reason: Reason
    level: ConflictLevel

    @classmethod
    def of(cls, conflict: Conflict) -> Self:
        return cls(
            speaker_id=conflict.speaker.id,
            reason=conflict.reason,
            level=conflict.level,
        )

    def covers(self, conflict: Conflict) -> bool:
        """Say whether this is the conflict, as it is now or as it was when worse."""
        return (
            self.speaker_id == conflict.speaker.id
            and self.reason == conflict.reason
            and self.level.is_as_bad_as(conflict.level)
        )


@final
class TabbitMoveError(TabbitError, ValueError):
    pass


@final
class TabbitJudgesElsewhereError(TabbitError):
    def __init__(self, places: Mapping[JudgeId, Place]) -> None:
        super().__init__(f"Judges {sorted(places)} are not where their moves start.")
        self.places = places


@final
class TabbitChairTakenError(TabbitError):
    def __init__(self, debate_ids: Sequence[DebateId]) -> None:
        super().__init__(f"Debates {debate_ids} would have more than one chair.")
        self.debate_ids = debate_ids


@final
class TabbitJudgesUnavailableError(TabbitError):
    def __init__(self, judge_ids: Sequence[JudgeId]) -> None:
        super().__init__(f"Judges {judge_ids} are not available for the round.")
        self.judge_ids = judge_ids


@final
class TabbitConflictsNotAcceptedError(TabbitError):
    """The conflicts are all of the ones that the moves have to accept."""

    def __init__(self, conflicts: Sequence[Conflict]) -> None:
        super().__init__("Judges would join debates without their conflicts accepted.")
        self.conflicts = conflicts


@final
class TabbitConflictsNotFoundError(TabbitError):
    def __init__(self, judge_ids: Sequence[JudgeId]) -> None:
        super().__init__(f"Judges {judge_ids} do not have a conflict that is accepted.")
        self.judge_ids = judge_ids


@final
@dataclass(frozen=True, slots=True)
class Move:
    """A judge leaving one place for another, and the conflicts that this accepts.

    Conflicts are accepted as a judge joins a debate. One that comes about while
    they are on it is accepted for their seat, not by a move.
    """

    origin: Place
    destination: Place
    accepting: Collection[AcceptedConflict]

    def __post_init__(self) -> None:
        if self.origin == self.destination:
            raise TabbitMoveError("A move must change where the judge is.")
        if not self.joins_debate and len(self.accepting) > 0:
            raise TabbitMoveError("Only a move to another debate accepts conflicts.")

    @property
    def joins_debate(self) -> bool:
        """Say whether the judge goes to a debate that they are not already on."""
        match self.destination:
            case Seat() as seat:
                return not seat.is_on_debate_of(self.origin)
            case Unplaced():
                return False
            case _:  # pragma: no cover
                assert_never(self.destination)


@final
@dataclass(frozen=True, slots=True)
class JudgedDebate:
    """Who a debate's judges judge. Once it has a ballot, it has been held."""

    speakers: Collection[Speaker]
    has_ballot: bool


@final
@dataclass(frozen=True, slots=True)
class Panels:
    """Where the judges are in a round, and what decides where they can go.

    Every judge in the tournament is in `judges`, and one without a seat is
    unplaced. `accepted` has the conflicts that were accepted for the seat that a
    judge is in.
    """

    judges: Mapping[JudgeId, Judge]
    unavailable: Collection[JudgeId]
    debates: Mapping[DebateId, JudgedDebate]
    seats: Mapping[JudgeId, Seat]
    accepted: Mapping[JudgeId, Collection[AcceptedConflict]]
    same_institution_rule: SameInstitutionRule

    def place(self, judge_id: JudgeId) -> Place:
        return self.seats.get(judge_id, Unplaced())

    def conflicts_in(self, judge_id: JudgeId, place: Place) -> list[Conflict]:
        """List the conflicts between a judge and the speakers that they would judge."""
        match place:
            case Seat(debate_id=debate_id):
                return find_conflicts(
                    [self.judges[judge_id]],
                    self.debates[debate_id].speakers,
                    self.same_institution_rule,
                )
            case Unplaced():
                return []
            case _:  # pragma: no cover
                assert_never(place)

    def is_accepted(self, conflict: Conflict) -> bool:
        """Say whether a conflict was accepted for the seat that the judge is in."""
        accepted = self.accepted.get(conflict.judge_id, [])
        return any(accepted_conflict.covers(conflict) for accepted_conflict in accepted)

    def seats_after(self, moves: Mapping[JudgeId, Move]) -> dict[JudgeId, Seat]:
        """Work out where the judges would be if these moves were made."""
        staying = {
            judge_id: seat
            for judge_id, seat in self.seats.items()
            if judge_id not in moves
        }
        arriving = {
            judge_id: move.destination
            for judge_id, move in moves.items()
            if isinstance(move.destination, Seat)
        }
        return staying | arriving

    def check_moves(self, moves: Mapping[JudgeId, Move]) -> None:
        """Check that judges can make their moves, all at the same time.

        Raises:
            TabbitJudgesNotFoundError: If a judge is not in the tournament.
            TabbitOtherDrawError: If a judge would go to a debate that is not in the
                round.
            TabbitJudgesElsewhereError: If a judge is not where their move starts.
            TabbitChairTakenError: If a debate would have more than one chair.
            TabbitJudgesUnavailableError: If a judge who is not available would join
                a debate that has not been held.
            TabbitConflictsNotAcceptedError: If a judge would join a debate without
                every conflict that they have with it being accepted.
            TabbitConflictsNotFoundError: If a move accepts a conflict that the judge
                does not have with the debate that they would join.
        """
        unknown = moves.keys() - self.judges.keys()
        if len(unknown) > 0:
            raise TabbitJudgesNotFoundError(set(unknown))

        seats_after = self.seats_after(moves)
        arriving = {
            judge_id: seat
            for judge_id, seat in seats_after.items()
            if judge_id in moves
        }
        if any(seat.debate_id not in self.debates for seat in arriving.values()):
            raise TabbitOtherDrawError

        elsewhere = {
            judge_id: self.place(judge_id)
            for judge_id, move in moves.items()
            if move.origin != self.place(judge_id)
        }
        if len(elsewhere) > 0:
            raise TabbitJudgesElsewhereError(elsewhere)

        chairs = collections.Counter(
            seat.debate_id
            for seat in seats_after.values()
            if seat.role == JudgeRole.CHAIR
        )
        crowded = [debate_id for debate_id, count in chairs.items() if count > 1]
        if len(crowded) > 0:
            raise TabbitChairTakenError(sorted(crowded))

        joining = {
            judge_id: seat
            for judge_id, seat in arriving.items()
            if moves[judge_id].joins_debate
        }
        absent = [
            judge_id
            for judge_id, seat in joining.items()
            if judge_id in self.unavailable
            and not self.debates[seat.debate_id].has_ballot
        ]
        if len(absent) > 0:
            raise TabbitJudgesUnavailableError(sorted(absent))

        to_accept = {
            judge_id: self.conflicts_in(judge_id, seat)
            for judge_id, seat in joining.items()
        }
        is_any_left_out = any(
            AcceptedConflict.of(conflict) not in moves[judge_id].accepting
            for judge_id, conflicts in to_accept.items()
            for conflict in conflicts
        )
        if is_any_left_out:
            raise TabbitConflictsNotAcceptedError(
                [
                    conflict
                    for conflicts in to_accept.values()
                    for conflict in conflicts
                ],
            )

        mistaken = [
            judge_id
            for judge_id, conflicts in to_accept.items()
            if not _are_among(moves[judge_id].accepting, conflicts)
        ]
        if len(mistaken) > 0:
            raise TabbitConflictsNotFoundError(sorted(mistaken))

    def check_acceptance(
        self,
        judge_id: JudgeId,
        accepting: Collection[AcceptedConflict],
    ) -> None:
        """Check that conflicts can be accepted for the seat that a judge is in.

        Raises:
            TabbitConflictsNotFoundError: If the judge does not have one of the
                conflicts in that seat.
        """
        conflicts = self.conflicts_in(judge_id, self.place(judge_id))
        if not _are_among(accepting, conflicts):
            raise TabbitConflictsNotFoundError([judge_id])


def _are_among(
    accepting: Collection[AcceptedConflict],
    conflicts: Collection[Conflict],
) -> bool:
    """Say whether each accepted conflict is one of these, as it is now."""
    current = {AcceptedConflict.of(conflict) for conflict in conflicts}
    return current.issuperset(accepting)
