import collections
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NewType
from typing import assert_never
from typing import final

from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictsBetweenJudges
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import ReasonWithJudge
from tabbit.debating.judges import ReasonWithSpeaker
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import Speaker
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.exceptions import TabbitError

DebateId = NewType("DebateId", int)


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
class TabbitJudgesHaveFeedbackError(TabbitError):
    def __init__(self, judge_ids: Sequence[JudgeId]) -> None:
        super().__init__(f"Judges {judge_ids} have feedback in their debates.")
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
        super().__init__(f"Judges {judge_ids} do not have a conflict to accept.")
        self.judge_ids = judge_ids


@final
@dataclass(frozen=True, slots=True)
class Seat:
    """A judge's place on the panel of a debate."""

    debate_id: DebateId
    role: JudgeRole

    def is_on_debate_of(self, place: Place) -> bool:
        return isinstance(place, Seat) and place.debate_id == self.debate_id


@final
@dataclass(frozen=True, slots=True)
class Unplaced:
    """The place of a judge who is on no debate in the round."""


type Place = Seat | Unplaced


@final
@dataclass(frozen=True, slots=True)
class AcceptedConflictWithSpeaker:
    """A conflict with a speaker that a judge is allowed to sit in spite of.

    The level is the one that the conflict has when it is accepted.
    """

    speaker_id: int
    reason: ReasonWithSpeaker
    level: ConflictLevel


@final
@dataclass(frozen=True, slots=True)
class AcceptedConflictWithJudge:
    """A conflict with another judge that a judge is allowed to sit in spite of.

    The level is the one that the conflict has when it is accepted.
    """

    other_judge_id: JudgeId
    reason: ReasonWithJudge
    level: ConflictLevel


type AcceptedConflict = AcceptedConflictWithSpeaker | AcceptedConflictWithJudge


def as_accepted(conflict: Conflict) -> AcceptedConflict:
    """Give what has to be accepted for a conflict as it is now."""
    match conflict:
        case ConflictWithSpeaker(speaker=speaker, reason=reason, level=level):
            return AcceptedConflictWithSpeaker(
                speaker_id=speaker.id,
                reason=reason,
                level=level,
            )
        case ConflictWithJudge(
            other_judge_id=other_judge_id,
            reason=reason,
            level=level,
        ):
            return AcceptedConflictWithJudge(
                other_judge_id=other_judge_id,
                reason=reason,
                level=level,
            )
        case _:  # pragma: no cover
            assert_never(conflict)


@final
@dataclass(frozen=True, slots=True)
class Move:
    """A judge leaving one place for another, and the conflicts that this accepts."""

    origin: Place
    destination: Place
    accepting: frozenset[AcceptedConflict]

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

    @property
    def leaves_debate(self) -> bool:
        """Say whether the judge comes off the debate that they are on."""
        match self.origin:
            case Seat() as seat:
                return not seat.is_on_debate_of(self.destination)
            case Unplaced():
                return False
            case _:  # pragma: no cover
                assert_never(self.origin)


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

    Every judge in the tournament is in `judges`. An accepted conflict has the level
    that it was accepted at, and one with a speaker is found by the judge, the
    speaker's ID, and the reason.
    """

    judges: Mapping[JudgeId, Judge]
    recorded_between_judges: ConflictsBetweenJudges
    unavailable: Collection[JudgeId]
    with_feedback: Collection[JudgeId]
    debates: Mapping[DebateId, JudgedDebate]
    seats: Mapping[JudgeId, Seat]
    accepted_with_speakers: Mapping[
        tuple[JudgeId, int, ReasonWithSpeaker],
        ConflictLevel,
    ]
    accepted_between_judges: Mapping[
        tuple[frozenset[JudgeId], ReasonWithJudge],
        ConflictLevel,
    ]
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule

    def place(self, judge_id: JudgeId) -> Place:
        return self.seats.get(judge_id, Unplaced())

    def conflicts_in(
        self,
        judge_id: JudgeId,
        seats: Mapping[JudgeId, Seat],
    ) -> list[Conflict]:
        """List the conflicts that a judge would have on their debate in these seats.

        They are as `conflicts_on` lists them, with the other judges in order of ID.
        """
        if judge_id not in seats:
            return []

        debate_id = seats[judge_id].debate_id
        on_debate = sorted(
            other_id for other_id, seat in seats.items() if seat.debate_id == debate_id
        )
        return self.conflicts_on(judge_id, debate_id, on_debate)

    def conflicts_on(
        self,
        judge_id: JudgeId,
        debate_id: DebateId,
        other_ids: Iterable[JudgeId],
    ) -> list[Conflict]:
        """List the conflicts that a judge would have on a debate with other judges.

        They are with the debate's speakers, and then with the other judges in the
        order given.
        """
        judge = self.judges[judge_id]
        return [
            *judge.conflicts_with_speakers(
                self.debates[debate_id].speakers,
                self.same_institution_rule,
            ),
            *judge.conflicts_with_judges(
                [self.judges[other_id] for other_id in other_ids],
                self.recorded_between_judges,
                self.panel_institution_rule,
            ),
        ]

    def is_accepted(self, conflict: Conflict) -> bool:
        """Say whether a conflict was accepted for the seat that the judge is in.

        One that has got worse since it was accepted is no longer accepted.
        """
        match conflict:
            case ConflictWithSpeaker(judge_id=judge_id, speaker=speaker, reason=reason):
                with_speaker = (judge_id, speaker.id, reason)
                accepted_at = self.accepted_with_speakers.get(with_speaker)
            case ConflictWithJudge(
                judge_id=judge_id,
                other_judge_id=other_judge_id,
                reason=reason,
            ):
                between_judges = (frozenset({judge_id, other_judge_id}), reason)
                accepted_at = self.accepted_between_judges.get(between_judges)
            case _:  # pragma: no cover
                assert_never(conflict)
        return accepted_at is not None and accepted_at.is_as_bad_as(conflict.level)

    def debates_with_unaccepted_conflicts(self) -> set[DebateId]:
        """Give the debates still to be held where a conflict has not been accepted."""
        return {
            seat.debate_id
            for judge_id, seat in self.seats.items()
            if not self.debates[seat.debate_id].has_ballot
            for conflict in self.conflicts_in(judge_id, self.seats)
            if not self.is_accepted(conflict)
        }

    def seats_after(self, moves: Mapping[JudgeId, Move]) -> dict[JudgeId, Seat]:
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
            TabbitJudgesHaveFeedbackError: If a judge would leave a debate in which
                they have given or received feedback.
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
            raise TabbitJudgesNotFoundError(unknown)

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

        held_by_feedback = [
            judge_id
            for judge_id, move in moves.items()
            if move.leaves_debate and judge_id in self.with_feedback
        ]
        if len(held_by_feedback) > 0:
            raise TabbitJudgesHaveFeedbackError(sorted(held_by_feedback))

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
            judge_id: self.conflicts_in(judge_id, seats_after) for judge_id in joining
        }
        is_any_left_out = any(
            as_accepted(conflict) not in moves[judge_id].accepting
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
        conflicts = self.conflicts_in(judge_id, self.seats)
        if not _are_among(accepting, conflicts):
            raise TabbitConflictsNotFoundError([judge_id])


def _are_among(
    accepting: Collection[AcceptedConflict],
    conflicts: Collection[Conflict],
) -> bool:
    current = {as_accepted(conflict) for conflict in conflicts}
    return current.issuperset(accepting)
