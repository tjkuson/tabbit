"""The rules for proposing which debates the free judges go on."""

import math
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating._pairing import cheapest_pairs
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import AcceptedConflict
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced
from tabbit.debating.panels import as_accepted
from tabbit.exceptions import TabbitError


@final
class TabbitJudgeScoreError(TabbitError, ValueError):
    pass


@final
@dataclass(frozen=True, slots=True)
class JudgeRecord:
    """A judge's score, highest role, and times they have judged each team, by ID."""

    score: int
    highest_role: JudgeRole
    times_judged: Mapping[int, int]

    def __post_init__(self) -> None:
        if self.score <= 0:
            raise TabbitJudgeScoreError("A judge's score must be above zero.")


@final
@dataclass(frozen=True, slots=True)
class ProposedSeat:
    """A seat proposed for a free judge, with the conflicts and teams judged before."""

    seat: Seat
    conflicts: Sequence[Conflict]
    judged_before: Mapping[int, int]

    @property
    def accepting(self) -> list[AcceptedConflict]:
        return [as_accepted(conflict) for conflict in self.conflicts]


@final
@dataclass(frozen=True, slots=True)
class PassedOver:
    """A free judge passed over as a debate's chair, and the conflicts behind it."""

    debate_id: DebateId
    judge_id: JudgeId
    conflicts: Sequence[Conflict]
    chair_conflicts_if_swapped: Sequence[Conflict]


@final
@dataclass(frozen=True, slots=True)
class Proposal:
    """Where a round's free judges should go."""

    to_hold_by_importance: Sequence[Sequence[DebateId]]
    seats: Mapping[JudgeId, ProposedSeat]
    passed_over: Sequence[PassedOver]
    left_out: Sequence[JudgeId]

    def moves(self) -> dict[JudgeId, Move]:
        return {
            judge_id: Move(
                origin=Unplaced(),
                destination=proposed.seat,
                accepting=frozenset(proposed.accepting),
            )
            for judge_id, proposed in self.seats.items()
        }


@final
@dataclass(frozen=True, slots=True)
class JudgeAllocation:
    """Where a round's judges are, and what decides where the free ones should go.

    Every judge in the tournament has a record.
    """

    panels: Panels
    records: Mapping[JudgeId, JudgeRecord]
    debates_by_importance: Sequence[Sequence[DebateId]]

    def propose(self) -> Proposal:
        """Propose a debate and a role for each free judge.

        Chairs are chosen first, without regard to the judges who are left. Panellists
        and then trainees follow, one to a debate at a time, with a plan for all who
        are left. Nobody who has a seat is moved, so a conflict between two judges
        counts only once one of them is seated.

        Each choice goes by these, the first counting for most:

        1. Nobody joins a debate that has been held, or one where they have a
           conflict that they can never sit with.
        2. As many debates as possible get a chair, and as many of the other
           judges as possible get a debate.
        3. Panellists keep the panels as even in size as possible, and so do
           trainees, who are counted apart.
        4. As few conflicts as possible are accepted, counting a judge's
           conflicts with one team or with one judge once.
        5. When panels cannot be the same size, the larger ones go to the more
           important debates.
        6. Stronger judges chair more important debates, which also get the
           chairs when there are too few. The others go to smaller panels first,
           and then to more important debates.
        7. Stronger judges join debates whose judges are weaker.
        8. Judges are kept from teams that they have judged, more so the more
           often.
        """
        levels = self._to_hold_by_importance()
        to_hold = [debate_id for level in levels for debate_id in level]
        free = [
            judge_id
            for judge_id in sorted(self.panels.judges)
            if judge_id not in self.panels.seats
            and judge_id not in self.panels.unavailable
        ]
        can_chair = [
            judge_id
            for judge_id in free
            if self.records[judge_id].highest_role == JudgeRole.CHAIR
        ]
        chaired = {
            seat.debate_id
            for seat in self.panels.seats.values()
            if seat.role == JudgeRole.CHAIR
        }
        chairless = [debate_id for debate_id in to_hold if debate_id not in chaired]
        chairs = self._choose_chairs(can_chair, chairless)
        with_vote = [
            judge_id
            for judge_id in free
            if judge_id not in chairs and self.records[judge_id].highest_role.has_vote
        ]
        trainees = [
            judge_id
            for judge_id in free
            if not self.records[judge_id].highest_role.has_vote
        ]
        seats = self._spread(
            JudgeRole.PANELLIST,
            with_vote,
            to_hold,
            {**self.panels.seats, **chairs},
        )
        seats = self._spread(JudgeRole.TRAINEE, trainees, to_hold, seats)
        return Proposal(
            to_hold_by_importance=levels,
            seats={
                judge_id: ProposedSeat(
                    seat=seats[judge_id],
                    conflicts=self.panels.conflicts_in(judge_id, seats),
                    judged_before=self._times_judged(
                        judge_id,
                        seats[judge_id].debate_id,
                    ),
                )
                for judge_id in free
                if judge_id in seats
            },
            passed_over=self._passed_over(can_chair, chairless, chairs),
            left_out=[judge_id for judge_id in free if judge_id not in seats],
        )

    def _spread(
        self,
        role: JudgeRole,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[JudgeId, Seat]:
        """Add judges to `seats`, one to a debate at a time, until none can join."""
        spare = list(judge_ids)
        seats = dict(seats)
        while True:
            first = self._plan_first_seats(role, spare, debate_ids, seats)
            if len(first) == 0:
                return seats

            seats |= first
            spare = [judge_id for judge_id in spare if judge_id not in first]

    def _plan_first_seats(
        self,
        role: JudgeRole,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[JudgeId, Seat]:
        """Plan a debate for each of these judges, and give the first seat on each.

        To keep the plan small, each debate is offered an even share of the judges
        and one more. A debate that takes its whole offer might have taken more, so
        the offer is then doubled.
        """
        to_accept = self._count_conflicts_to_accept(judge_ids, debate_ids, seats)
        can_join = [judge_id for judge_id in judge_ids if len(to_accept[judge_id]) > 0]
        if len(can_join) == 0:
            return {}

        importance = self._importance()
        level_count = len(self._to_hold_by_importance())
        counted = self._counted_for(role, seats)
        sizes = {debate_id: len(counted[debate_id]) for debate_id in debate_ids}
        scores_so_far = self._scores_so_far(role, debate_ids, seats)
        offered = math.ceil(len(can_join) / len(debate_ids)) + 1
        while True:
            costs = {
                judge_id: {
                    (debate_id, size): self._cost_to_join(
                        judge_id,
                        debate_id,
                        size=size,
                        conflicted=conflicted,
                        importance=importance[debate_id],
                        level_count=level_count,
                        score_so_far=scores_so_far[debate_id],
                    )
                    for debate_id, conflicted in to_accept[judge_id].items()
                    for size in range(
                        sizes[debate_id] + 1,
                        sizes[debate_id] + offered + 1,
                    )
                }
                for judge_id in can_join
            }
            plan = cheapest_pairs(costs)
            full = [
                debate_id
                for debate_id, size in plan.values()
                if size == sizes[debate_id] + offered
            ]
            if len(full) == 0:
                return {
                    judge_id: Seat(debate_id=debate_id, role=role)
                    for judge_id, (debate_id, size) in plan.items()
                    if size == sizes[debate_id] + 1
                }

            offered *= 2

    def _choose_chairs(
        self,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
    ) -> dict[JudgeId, Seat]:
        seats = self.panels.seats
        to_accept = self._count_conflicts_to_accept(judge_ids, debate_ids, seats)
        importance = self._importance()
        scores_so_far = self._scores_so_far(JudgeRole.CHAIR, debate_ids, seats)
        costs = {
            judge_id: {
                debate_id: self._cost_to_chair(
                    judge_id,
                    debate_id,
                    conflicted=conflicted,
                    importance=importance[debate_id],
                    score_so_far=scores_so_far[debate_id],
                )
                for debate_id, conflicted in to_accept[judge_id].items()
            }
            for judge_id in judge_ids
        }
        return {
            judge_id: Seat(debate_id=debate_id, role=JudgeRole.CHAIR)
            for judge_id, debate_id in cheapest_pairs(costs).items()
        }

    def _cost_to_chair(
        self,
        judge_id: JudgeId,
        debate_id: DebateId,
        *,
        conflicted: int,
        importance: int,
        score_so_far: int,
    ) -> tuple[int, int, int, int]:
        """Give what counts against a judge as chair, the first counting for most."""
        return (
            conflicted,
            *self._cost_in_any_seat(
                judge_id,
                debate_id,
                worth=importance,
                score_so_far=score_so_far,
            ),
        )

    def _cost_to_join(
        self,
        judge_id: JudgeId,
        debate_id: DebateId,
        *,
        size: int,
        conflicted: int,
        importance: int,
        level_count: int,
        score_so_far: int,
    ) -> tuple[int, int, int, int, int, int]:
        """Give what counts against a judge on a panel, the first counting for most.

        `size` counts the judge. A seat on any smaller panel is worth more to a
        stronger judge, as importance has only `level_count` steps.
        """
        return (
            size,
            conflicted,
            -importance,
            *self._cost_in_any_seat(
                judge_id,
                debate_id,
                worth=importance - size * level_count,
                score_so_far=score_so_far,
            ),
        )

    def _cost_in_any_seat(
        self,
        judge_id: JudgeId,
        debate_id: DebateId,
        *,
        worth: int,
        score_so_far: int,
    ) -> tuple[int, int, int]:
        """Give what counts against a judge in a seat of this worth, chair or not."""
        score = self.records[judge_id].score
        times_judged = self._times_judged(judge_id, debate_id)
        return (
            -score * worth,
            score * score_so_far,
            sum(times_judged.values()),
        )

    def _count_conflicts_to_accept(
        self,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[JudgeId, dict[DebateId, int]]:
        """Count who each judge has a conflict with on each debate they can join."""
        on_debate: dict[DebateId, list[JudgeId]] = {
            debate_id: [] for debate_id in debate_ids
        }
        for judge_id, seat in sorted(seats.items()):
            if seat.debate_id in on_debate:
                on_debate[seat.debate_id].append(judge_id)
        conflicts = {
            judge_id: {
                debate_id: self.panels.conflicts_on(
                    judge_id,
                    debate_id,
                    on_debate[debate_id],
                )
                for debate_id in debate_ids
            }
            for judge_id in judge_ids
        }
        return {
            judge_id: {
                debate_id: _count_teams_and_judges(on_joining)
                for debate_id, on_joining in of_judge.items()
                if all(conflict.level != ConflictLevel.NEVER for conflict in on_joining)
            }
            for judge_id, of_judge in conflicts.items()
        }

    def _scores_so_far(
        self,
        role: JudgeRole,
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[DebateId, int]:
        counted = self._counted_for(role, seats)
        return {
            debate_id: sum(
                self.records[judge_id].score for judge_id in counted[debate_id]
            )
            for debate_id in debate_ids
        }

    def _to_hold_by_importance(self) -> list[list[DebateId]]:
        levels = [
            [
                debate_id
                for debate_id in level
                if not self.panels.debates[debate_id].has_ballot
            ]
            for level in self.debates_by_importance
        ]
        return [level for level in levels if len(level) > 0]

    def _importance(self) -> dict[DebateId, int]:
        from_least = reversed(self._to_hold_by_importance())
        return {
            debate_id: number
            for number, level in enumerate(from_least, start=1)
            for debate_id in level
        }

    def _counted_for(
        self,
        role: JudgeRole,
        seats: Mapping[JudgeId, Seat],
    ) -> dict[DebateId, list[JudgeId]]:
        """List the judges on each debate who are counted when a role is given out."""
        counted: dict[DebateId, list[JudgeId]] = {
            debate_id: [] for debate_id in self.panels.debates
        }
        for judge_id, seat in seats.items():
            if seat.role.has_vote == role.has_vote:
                counted[seat.debate_id].append(judge_id)
        return counted

    def _times_judged(self, judge_id: JudgeId, debate_id: DebateId) -> dict[int, int]:
        """Give how many times a judge has judged each team on a debate, if any."""
        team_ids = {
            speaker.team_id for speaker in self.panels.debates[debate_id].speakers
        }
        return {
            team_id: times
            for team_id, times in self.records[judge_id].times_judged.items()
            if team_id in team_ids
        }

    def _passed_over(
        self,
        can_chair: Sequence[JudgeId],
        chairless: Sequence[DebateId],
        chairs: Mapping[JudgeId, Seat],
    ) -> list[PassedOver]:
        chair_of = {seat.debate_id: judge_id for judge_id, seat in chairs.items()}
        importance = self._importance()
        passed_over: list[PassedOver] = []
        for debate_id in chairless:
            to_spare = [
                judge_id
                for judge_id in can_chair
                if judge_id not in chairs
                or importance[chairs[judge_id].debate_id] < importance[debate_id]
            ]
            if debate_id in chair_of:
                chair_id = chair_of[debate_id]
                passed_over += [
                    PassedOver(
                        debate_id=debate_id,
                        judge_id=judge_id,
                        conflicts=self._conflicts_as_chair(judge_id, debate_id),
                        chair_conflicts_if_swapped=self._chair_conflicts_if_swapped(
                            chair_id,
                            judge_id,
                            chairs,
                        ),
                    )
                    for judge_id in to_spare
                    if self.records[judge_id].score > self.records[chair_id].score
                ]
            else:
                passed_over += [
                    PassedOver(
                        debate_id=debate_id,
                        judge_id=judge_id,
                        conflicts=self._conflicts_as_chair(judge_id, debate_id),
                        chair_conflicts_if_swapped=[],
                    )
                    for judge_id in to_spare
                ]
        return passed_over

    def _chair_conflicts_if_swapped(
        self,
        chair_id: JudgeId,
        judge_id: JudgeId,
        chairs: Mapping[JudgeId, Seat],
    ) -> list[Conflict]:
        if judge_id not in chairs:
            return []
        return self._conflicts_as_chair(chair_id, chairs[judge_id].debate_id)

    def _conflicts_as_chair(
        self,
        judge_id: JudgeId,
        debate_id: DebateId,
    ) -> list[Conflict]:
        """List the conflicts that a judge would have on a debate as it is."""
        on_debate = sorted(
            other_id
            for other_id, seat in self.panels.seats.items()
            if seat.debate_id == debate_id
        )
        return self.panels.conflicts_on(judge_id, debate_id, on_debate)


def _count_teams_and_judges(conflicts: Sequence[Conflict]) -> int:
    team_ids: set[int] = set()
    judge_ids: set[JudgeId] = set()
    for conflict in conflicts:
        match conflict:
            case ConflictWithSpeaker(speaker=speaker):
                team_ids.add(speaker.team_id)
            case ConflictWithJudge(other_judge_id=other_judge_id):
                judge_ids.add(other_judge_id)
            case _:  # pragma: no cover
                assert_never(conflict)
    return len(team_ids) + len(judge_ids)
