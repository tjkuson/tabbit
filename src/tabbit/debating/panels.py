import collections
import enum
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.judges import AcceptedConflict
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgePool
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import ReasonWithJudge
from tabbit.debating.judges import ReasonWithSpeaker
from tabbit.debating.judges import Speaker
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.exceptions import TabbitError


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
class TabbitJudgesHaveBallotsError(TabbitError):
    def __init__(self, judge_ids: Sequence[JudgeId]) -> None:
        super().__init__(f"Judges {judge_ids} have given ballots in their debates.")
        self.judge_ids = judge_ids


@final
class TabbitBallotsEnteredError(TabbitError):
    def __init__(self, debate_ids: Sequence[DebateId]) -> None:
        super().__init__(f"The ballots of debates {debate_ids} have been entered.")
        self.debate_ids = debate_ids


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
    debate_id: DebateId
    role: JudgeRole

    def is_on_debate_of(self, place: Place) -> bool:
        return isinstance(place, Seat) and place.debate_id == self.debate_id


@final
@dataclass(frozen=True, slots=True)
class Unplaced:
    pass


type Place = Seat | Unplaced


@final
@dataclass(frozen=True, slots=True)
class Move:
    origin: Place
    destination: Place
    accepting: frozenset[AcceptedConflict]

    def __post_init__(self) -> None:
        if self.origin == self.destination:
            raise TabbitMoveError("A move must change where the judge is.")
        if not self.joins_debate and len(self.accepting) > 0:
            raise TabbitMoveError("Only a move to another debate accepts conflicts.")

    @property
    def stays_on_debate(self) -> bool:
        match self.destination:
            case Seat() as seat:
                return seat.is_on_debate_of(self.origin)
            case Unplaced():
                return False
            case _:  # pragma: no cover
                assert_never(self.destination)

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
class Attendance(enum.Enum):
    """Whether a member of a panel saw the debate through."""

    ABSENT = "absent"
    GAVE_BALLOT = "gave_ballot"


@final
@dataclass(frozen=True, slots=True)
class JudgedDebate:
    """A debate, and the panel that its result has, if each judge gave a ballot.

    Only the judges on that panel can then have a vote in the debate, and those who
    gave a ballot keep theirs. A chair who settled level votes stays in the chair, as
    somebody else in it might have voted for the other team.
    """

    team_ids: Collection[int]
    speakers: Collection[Speaker]
    status: DebateStatus
    panel: Mapping[JudgeId, Attendance]
    settled_by: JudgeId | NoCastingVote = NoCastingVote

    def has_ballot_from(self, judge_id: JudgeId) -> bool:
        return self.panel.get(judge_id) == Attendance.GAVE_BALLOT

    def can_have_vote(self, judge_id: JudgeId) -> bool:
        return len(self.panel) == 0 or judge_id in self.panel

    def can_have_role(self, judge_id: JudgeId, role: JudgeRole) -> bool:
        if judge_id == self.settled_by:
            return role == JudgeRole.CHAIR
        elif role.has_vote:
            return self.can_have_vote(judge_id)
        else:
            return not self.has_ballot_from(judge_id)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Acceptances:
    """The level at which each conflict in a round was accepted.

    One with a speaker is found by the judge, the speaker's ID, and the reason.
    """

    with_speakers: Mapping[tuple[JudgeId, int, ReasonWithSpeaker], ConflictLevel]
    between_judges: Mapping[tuple[frozenset[JudgeId], ReasonWithJudge], ConflictLevel]

    def cover(self, conflict: Conflict) -> bool:
        """Say whether a conflict was accepted, and has not got worse since."""
        match conflict:
            case ConflictWithSpeaker(judge_id=judge_id, speaker=speaker, reason=reason):
                with_speaker = (judge_id, speaker.id, reason)
                accepted_at = self.with_speakers.get(with_speaker)
            case ConflictWithJudge(
                judge_id=judge_id,
                other_judge_id=other_judge_id,
                reason=reason,
            ):
                between_judges = (frozenset({judge_id, other_judge_id}), reason)
                accepted_at = self.between_judges.get(between_judges)
            case _:  # pragma: no cover
                assert_never(conflict)
        return accepted_at is not None and accepted_at.is_as_bad_as(conflict.level)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Panels:
    """Where the judges are in a round, and what decides where they can go."""

    pool: JudgePool
    unavailable: Collection[JudgeId]
    debates: Mapping[DebateId, JudgedDebate]
    seats: Mapping[JudgeId, Seat]
    acceptances: Acceptances
    with_feedback: Collection[JudgeId]

    def place(self, judge_id: JudgeId) -> Place:
        return self.seats.get(judge_id, Unplaced())

    def is_free(self, judge_id: JudgeId) -> bool:
        """Say whether a judge is on no debate, or on one that was forfeited."""
        place = self.place(judge_id)
        match place:
            case Seat(debate_id=debate_id):
                return self._is_forfeited(debate_id)
            case Unplaced():
                return True
            case _:  # pragma: no cover
                assert_never(place)

    def has_given_ballot(self, judge_id: JudgeId) -> bool:
        return any(debate.has_ballot_from(judge_id) for debate in self.debates.values())

    def _is_forfeited(self, debate_id: DebateId) -> bool:
        return self.debates[debate_id].status == DebateStatus.FORFEITED

    def conflicts_in(
        self,
        judge_id: JudgeId,
        seats: Mapping[JudgeId, Seat],
    ) -> list[Conflict]:
        """List the conflicts that a judge would have on their debate in these seats."""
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
        """List the conflicts that a judge would have on a debate with other judges."""
        speakers = self.debates[debate_id].speakers
        return self.pool.list_conflicts(judge_id, speakers, other_ids)

    def debates_with_unaccepted_conflicts(self) -> set[DebateId]:
        """Give the debates still to be held where a conflict has not been accepted."""
        return {
            seat.debate_id
            for judge_id, seat in self.seats.items()
            if self.debates[seat.debate_id].status == DebateStatus.TO_BE_HELD
            for conflict in self.conflicts_in(judge_id, self.seats)
            if not self.acceptances.cover(conflict)
        }

    def roles_to_join(self, debate_id: DebateId) -> list[JudgeRole]:
        """List the roles that a free judge could join a debate in."""
        if self._is_forfeited(debate_id):
            return []

        debate = self.debates[debate_id]
        can_anyone_vote = any(
            self.is_free(judge_id) and debate.can_have_vote(judge_id)
            for judge_id in self.pool.judges
        )
        return [
            role
            for role in self._open_roles(debate_id, self.seats)
            if can_anyone_vote or not role.has_vote
        ]

    def roles_to_change_to(self, judge_id: JudgeId) -> list[JudgeRole]:
        if judge_id not in self.seats:
            return []

        seat = self.seats[judge_id]
        debate = self.debates[seat.debate_id]
        others = {
            other_id: other_seat
            for other_id, other_seat in self.seats.items()
            if other_id != judge_id
        }
        return [
            role
            for role in self._open_roles(seat.debate_id, others)
            if role != seat.role and debate.can_have_role(judge_id, role)
        ]

    def _open_roles(
        self,
        debate_id: DebateId,
        seats: Mapping[JudgeId, Seat],
    ) -> list[JudgeRole]:
        """List the roles that one more judge could have beside those in the seats."""
        taken = [seat.role for seat in seats.values() if seat.debate_id == debate_id]
        return [
            role
            for role in JudgeRole
            if not (role == JudgeRole.CHAIR and JudgeRole.CHAIR in taken)
        ]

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

    def debates_with_another_chair(
        self,
        after: Mapping[JudgeId, Seat],
    ) -> set[DebateId]:
        """List the debates that would have another judge in the chair, or nobody."""
        changed = self.seats.items() ^ after.items()
        return {seat.debate_id for _, seat in changed if seat.role == JudgeRole.CHAIR}

    def check_moves(self, moves: Mapping[JudgeId, Move]) -> None:
        """Check that judges can make their moves, all at the same time.

        Raises:
            TabbitJudgesNotFoundError: If a judge is not in the tournament.
            TabbitOtherDrawError: If a judge would go to a debate that is not in the
                round.
            TabbitJudgesElsewhereError: If a judge is not where their move starts.
            TabbitJudgesHaveFeedbackError: If a judge has given or received feedback
                in a debate that they would leave.
            TabbitJudgesHaveBallotsError: If a judge would lose their vote in a
                debate for which they have given a ballot, or the chair of one that
                they settled.
            TabbitBallotsEnteredError: If a judge would get a vote in a debate that
                was decided by ballots from a panel without them.
            TabbitChairTakenError: If a debate would have more than one chair.
            TabbitTeamWithdrewError: If a judge would join a forfeited debate.
            TabbitJudgesUnavailableError: If a judge who is not available would join
                a debate that has not been held.
            TabbitConflictsNotAcceptedError: If a judge would join a debate without
                every conflict that they have with it being accepted.
            TabbitConflictsNotFoundError: If a move accepts a conflict that the judge
                does not have with the debate that they would join.
        """
        unknown = moves.keys() - self.pool.judges.keys()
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
            if judge_id in self.with_feedback and not move.stays_on_debate
        ]
        if len(held_by_feedback) > 0:
            raise TabbitJudgesHaveFeedbackError(sorted(held_by_feedback))

        losing_votes = [
            judge_id
            for judge_id, move in moves.items()
            for debate_id, debate in self.debates.items()
            if debate.has_ballot_from(judge_id)
            and not _keeps_vote(judge_id, debate_id, debate, move.destination)
        ]
        if len(losing_votes) > 0:
            raise TabbitJudgesHaveBallotsError(sorted(losing_votes))

        too_late = {
            debate_id
            for judge_id, move in moves.items()
            for debate_id, debate in self.debates.items()
            if _has_vote_in(debate_id, move.destination)
            and not debate.can_have_vote(judge_id)
        }
        if len(too_late) > 0:
            raise TabbitBallotsEnteredError(sorted(too_late))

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
        if any(self._is_forfeited(seat.debate_id) for seat in joining.values()):
            raise TabbitTeamWithdrewError

        absent = [
            judge_id
            for judge_id, seat in joining.items()
            if judge_id in self.unavailable
            and self.debates[seat.debate_id].status == DebateStatus.TO_BE_HELD
        ]
        if len(absent) > 0:
            raise TabbitJudgesUnavailableError(sorted(absent))

        to_accept = {
            judge_id: self.conflicts_in(judge_id, seats_after) for judge_id in joining
        }
        is_any_left_out = any(
            conflict.as_accepted() not in moves[judge_id].accepting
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


def _has_vote_in(debate_id: DebateId, place: Place) -> bool:
    match place:
        case Seat(role=role):
            return place.debate_id == debate_id and role.has_vote
        case Unplaced():
            return False
        case _:  # pragma: no cover
            assert_never(place)


def _keeps_vote(
    judge_id: JudgeId,
    debate_id: DebateId,
    debate: JudgedDebate,
    place: Place,
) -> bool:
    match place:
        case Seat(role=role):
            return place.debate_id == debate_id and debate.can_have_role(judge_id, role)
        case Unplaced():
            return False
        case _:  # pragma: no cover
            assert_never(place)


def _are_among(
    accepting: Collection[AcceptedConflict],
    conflicts: Collection[Conflict],
) -> bool:
    current = {conflict.as_accepted() for conflict in conflicts}
    return current.issuperset(accepting)
