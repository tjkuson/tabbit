import math
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import assert_never
from typing import final

from tabbit.debating._pairing import cheapest_pairs_between
from tabbit.debating.judges import AcceptedConflict
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panel_sizes import PanelSizes
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Place
from tabbit.debating.panels import Seat
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import DebateStatus
from tabbit.exceptions import TabbitError


@final
class TabbitJudgeScoreError(TabbitError, ValueError):
    pass


@final
@dataclass(frozen=True, slots=True)
class JudgeRecord:
    score: int
    highest_role: JudgeRole
    times_judged: Mapping[int, int]

    def __post_init__(self) -> None:
        if self.score <= 0:
            raise TabbitJudgeScoreError("A judge's score must be above zero.")


@final
@dataclass(frozen=True, slots=True)
class ProposedSeat:
    origin: Place
    seat: Seat
    conflicts: Sequence[Conflict]
    judged_before: Mapping[int, int]

    @property
    def accepting(self) -> list[AcceptedConflict]:
        return [conflict.as_accepted() for conflict in self.conflicts]


@final
@dataclass(frozen=True, slots=True)
class PassedOver:
    debate_id: DebateId
    judge_id: JudgeId
    conflicts: Sequence[Conflict]
    chair_conflicts_if_swapped: Sequence[Conflict]


@final
@dataclass(frozen=True, slots=True)
class Proposal:
    to_hold_by_importance: Sequence[Sequence[DebateId]]
    seats: Mapping[JudgeId, ProposedSeat]
    passed_over: Sequence[PassedOver]
    left_out: Sequence[JudgeId]

    def moves(self) -> dict[JudgeId, Move]:
        return {
            judge_id: Move(
                origin=proposed.origin,
                destination=proposed.seat,
                accepting=frozenset(proposed.accepting),
            )
            for judge_id, proposed in self.seats.items()
        }


@final
@dataclass(frozen=True, slots=True, kw_only=True, order=True)
class Coverage:
    """How well a round's debates are covered, where more is better.

    An earlier field counts for more than all of the later ones.
    """

    chairs: int
    full_panels: int
    judges_with_vote: int


@final
@dataclass(frozen=True, slots=True)
class Attempt:
    """Where every judge would go if some could not chair some of the debates."""

    ruled_out: frozenset[tuple[JudgeId, DebateId]]
    seats: Mapping[JudgeId, Seat]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class JudgeAllocation:
    """Where a round's judges are, and what decides where the free ones should go.

    Every judge in the tournament has a record. `smallest_panel` is how many judges with
    a vote each debate should have at least.
    """

    panels: Panels
    records: Mapping[JudgeId, JudgeRecord]
    debates_by_importance: Sequence[Sequence[DebateId]]
    panel_sizes: PanelSizes
    smallest_panel: int

    def propose(self) -> Proposal:
        """Propose a debate and a role for each free judge.

        A judge on a forfeited debate is free, and leaves it if there is another.
        Chairs are chosen first, without regard to the judges who are left. Panellists
        and then trainees follow, one to a debate at a time, with a plan for all who
        are left. If a chair's conflicts with those who are left out keep their panel
        from being full, the debate's other possible chairs are tried, from the best.
        That finds a good plan but not always the best, so a panel can stay smaller
        than it had to if there are many conflicts between judges.

        Each choice goes by these, the first counting for most:

        1. Nobody joins a debate that has been held, or one where they have a
           conflict that they can never sit with.
        2. As many debates as possible get a chair, and as many of the other
           judges as possible get a debate.
        3. Panellists fill each panel up to the size that it should be, and the
           others then keep the panels as even in size as possible. So do
           trainees, who are counted apart. If a format needs an odd number of
           judges with a vote, the others join in twos, the more important
           debates first. One with nobody to join with is left out. A panel
           without a chair keeps a place for them.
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
        free = self._list_free_judges()
        seats = self._place_judges()
        chairs = {
            judge_id: seats[judge_id]
            for judge_id in free
            if judge_id in seats and seats[judge_id].role == JudgeRole.CHAIR
        }
        return Proposal(
            to_hold_by_importance=self._to_hold_by_importance(),
            seats={
                judge_id: ProposedSeat(
                    origin=self.panels.place(judge_id),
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
            passed_over=self._passed_over(
                [judge_id for judge_id in free if self._can_chair(judge_id)],
                self._list_debates_to_chair(),
                chairs,
                seats,
            ),
            left_out=[judge_id for judge_id in free if judge_id not in seats],
        )

    def _list_free_judges(self) -> list[JudgeId]:
        return [
            judge_id
            for judge_id in sorted(self.panels.pool.judges)
            if self.panels.is_free(judge_id) and judge_id not in self.panels.unavailable
        ]

    def _list_seated_judges(self) -> dict[JudgeId, Seat]:
        return {
            judge_id: seat
            for judge_id, seat in self.panels.seats.items()
            if not self.panels.is_free(judge_id)
        }

    def _can_chair(self, judge_id: JudgeId) -> bool:
        return self.records[judge_id].highest_role == JudgeRole.CHAIR

    def _list_debates_to_chair(self) -> list[DebateId]:
        chaired = _list_chaired(self._list_seated_judges())
        return [
            debate_id
            for level in self._to_hold_by_importance()
            for debate_id in level
            if debate_id not in chaired
        ]

    def _place_judges(self) -> Mapping[JudgeId, Seat]:
        """Place every judge, with other chairs where that covers the round better."""
        best: Attempt = self._attempt(frozenset())
        for debate_id in self._list_debates_to_chair():
            attempts = [best, *self._try_other_chairs(debate_id, best)]
            best = max(attempts, key=self._cover)
        return best.seats

    def _try_other_chairs(self, debate_id: DebateId, attempt: Attempt) -> list[Attempt]:
        """Rule out one chair after another, until nobody left out would join them."""
        others = []
        chair_id = self._find_chair_in_the_way(debate_id, attempt.seats)
        while chair_id is not None:
            attempt = self._attempt(attempt.ruled_out | {(chair_id, debate_id)})
            others.append(attempt)
            chair_id = self._find_chair_in_the_way(debate_id, attempt.seats)
        return others

    def _find_chair_in_the_way(
        self,
        debate_id: DebateId,
        seats: Mapping[JudgeId, Seat],
    ) -> JudgeId | None:
        """Find the chair of a small panel who can never sit with a judge left out."""
        panel = self._counted_for(JudgeRole.PANELLIST, seats)[debate_id]
        if self._is_full(len(panel)):
            return None

        left_out = [
            judge_id
            for judge_id in self._list_free_judges()
            if judge_id not in seats and self.records[judge_id].highest_role.has_vote
        ]
        for judge_id in panel:
            is_chair = seats[judge_id].role == JudgeRole.CHAIR
            if is_chair and self._count_never_together(judge_id, left_out) > 0:
                return judge_id
        return None

    def _full_size(self, judge_count: int) -> int:
        return self.panel_sizes.with_room_for(judge_count, smallest=self.smallest_panel)

    def _is_full(self, judge_count: int) -> bool:
        return judge_count == self._full_size(judge_count)

    def _cover(self, attempt: Attempt) -> Coverage:
        panels = self._counted_for(JudgeRole.PANELLIST, attempt.seats)
        return Coverage(
            chairs=sum(seat.role == JudgeRole.CHAIR for seat in attempt.seats.values()),
            full_panels=sum(self._is_full(len(panel)) for panel in panels.values()),
            judges_with_vote=sum(len(panel) for panel in panels.values()),
        )

    def _attempt(self, ruled_out: frozenset[tuple[JudgeId, DebateId]]) -> Attempt:
        to_hold = [
            debate_id for level in self._to_hold_by_importance() for debate_id in level
        ]
        free = self._list_free_judges()
        chairs = self._choose_chairs(
            [judge_id for judge_id in free if self._can_chair(judge_id)],
            self._list_debates_to_chair(),
            ruled_out,
        )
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
        seats = {**self._list_seated_judges(), **chairs}
        full_sizes = self._list_full_sizes(to_hold, seats)
        seats = self._fill_panels(with_vote, full_sizes, seats)
        match self.panel_sizes:
            case PanelSizes.ANY:
                role = JudgeRole.PANELLIST
                spare = [judge_id for judge_id in with_vote if judge_id not in seats]
                seats = self._spread(role, spare, to_hold, seats)
            case PanelSizes.ODD:
                seats = self._add_in_twos(with_vote, to_hold, seats)
            case _:  # pragma: no cover
                assert_never(self.panel_sizes)
        seats = self._spread(JudgeRole.TRAINEE, trainees, to_hold, seats)
        return Attempt(ruled_out, seats)

    def _list_full_sizes(
        self,
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[DebateId, int]:
        taken = self._count_places_taken(seats)
        return {
            debate_id: self._full_size(taken[debate_id]) for debate_id in debate_ids
        }

    def _count_places_taken(
        self,
        seats: Mapping[JudgeId, Seat],
    ) -> dict[DebateId, int]:
        """Count each panel's judges, and the chair whom it still needs if it is odd."""
        counted = self._counted_for(JudgeRole.PANELLIST, seats)
        taken = {debate_id: len(panel) for debate_id, panel in counted.items()}
        if self.panel_sizes == PanelSizes.ODD:
            for debate_id in taken.keys() - _list_chaired(seats):
                taken[debate_id] += 1
        return taken

    def _add_in_twos(
        self,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[JudgeId, Seat]:
        """Add two panellists at a time to the panels.

        A panel only grows if two judges can join it as well as every more important
        one that grows.
        """
        full_sizes = self._list_full_sizes(debate_ids, seats)
        seats = dict(seats)
        size = min(full_sizes.values(), default=1) + 2
        while size <= len(self.panels.pool.judges):
            grown = self._add_two_each(judge_ids, debate_ids, seats, size)
            if len(grown) == len(seats):
                size += 2
            seats = grown
        return seats

    def _add_two_each(
        self,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
        seats: Mapping[JudgeId, Seat],
        size: int,
    ) -> dict[JudgeId, Seat]:
        """Add two judges to each panel that they would take to this size, if any can."""
        taken = self._count_places_taken(seats)
        two_short = [
            debate_id for debate_id in debate_ids if taken[debate_id] == size - 2
        ]
        spare = [judge_id for judge_id in judge_ids if judge_id not in seats]
        growing: dict[DebateId, int] = {}
        filled = dict(seats)
        for debate_id in two_short:
            wanted: dict[DebateId, int] = {**growing, debate_id: size}
            joining = 2 * len(wanted)
            if joining > len(spare):
                return filled

            grown = self._fill_panels(spare, wanted, seats)
            if len(grown) == len(seats) + joining:
                growing = wanted
                filled = grown
        return filled

    def _fill_panels(
        self,
        judge_ids: Sequence[JudgeId],
        sizes: Mapping[DebateId, int],
        seats: Mapping[JudgeId, Seat],
    ) -> dict[JudgeId, Seat]:
        """Add panellists to `seats`, one to a debate at a time, up to these sizes.

        There is a plan for everyone who is left each time. If it puts judges on a
        panel who can never sit together, one of them is kept off that panel, and there
        is a new plan before anybody joins. The weakest are left out if there are too
        few seats, as even one on the largest panel is worth something.
        """
        role = JudgeRole.PANELLIST
        largest = max(sizes.values(), default=0)
        seats = dict(seats)
        kept_off: set[tuple[JudgeId, DebateId]] = set()
        while True:
            taken = self._count_places_taken(seats)
            offered = {
                debate_id: range(taken[debate_id] + 1, size + 1)
                for debate_id, size in sizes.items()
                if taken[debate_id] < size
            }
            spare = [judge_id for judge_id in judge_ids if judge_id not in seats]
            with_everyone = self._count_conflicts_to_accept(spare, list(offered), seats)
            to_accept = {
                judge_id: {
                    debate_id: conflicted
                    for debate_id, conflicted in of_judge.items()
                    if (judge_id, debate_id) not in kept_off
                }
                for judge_id, of_judge in with_everyone.items()
            }
            costs = self._costs_by_panel(
                role,
                to_accept,
                offered,
                seats,
                any_seat=largest * len(self._to_hold_by_importance()),
            )
            plan = cheapest_pairs_between(costs)
            if len(plan) == 0:
                return seats

            clashing = self._choose_who_to_keep_off(plan, to_accept)
            if len(clashing) > 0:
                kept_off |= clashing
            else:
                kept_off = set()
                seats |= {
                    judge_id: Seat(debate_id=debate_id, role=role)
                    for judge_id, (debate_id, size) in plan.items()
                    if size == taken[debate_id] + 1
                }

    def _choose_who_to_keep_off(
        self,
        plan: Mapping[JudgeId, tuple[DebateId, int]],
        can_join: Mapping[JudgeId, Collection[DebateId]],
    ) -> set[tuple[JudgeId, DebateId]]:
        """Choose one judge from each planned panel that has any who cannot sit together.

        That is the one who can join the most panels. If several can, it is the one who
        can never sit with the most judges who can join this panel, and then the weakest.
        """
        joining: dict[DebateId, list[JudgeId]] = {}
        for judge_id, (debate_id, _) in plan.items():
            joining.setdefault(debate_id, []).append(judge_id)
        kept_off = set()
        for debate_id, together in joining.items():
            everyone = [
                judge_id
                for judge_id, debate_ids in can_join.items()
                if debate_id in debate_ids
            ]
            candidates = [
                (
                    len(can_join[judge_id]),
                    self._count_never_together(judge_id, everyone),
                    -self.records[judge_id].score,
                    judge_id,
                )
                for judge_id in together
                if self._count_never_together(judge_id, together) > 0
            ]
            if len(candidates) > 0:
                *_, judge_id = max(candidates)
                kept_off.add((judge_id, debate_id))
        return kept_off

    def _count_never_together(
        self,
        judge_id: JudgeId,
        other_ids: Collection[JudgeId],
    ) -> int:
        never = {
            conflict.other_judge_id
            for conflict in self.panels.pool.list_conflicts_with_judges(
                judge_id,
                other_ids,
            )
            if conflict.level == ConflictLevel.NEVER
        }
        return len(never)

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

        counted = self._counted_for(role, seats)
        sizes = {debate_id: len(counted[debate_id]) for debate_id in debate_ids}
        offered = math.ceil(len(can_join) / len(debate_ids)) + 1
        while True:
            costs = self._costs_by_panel(
                role,
                {judge_id: to_accept[judge_id] for judge_id in can_join},
                {
                    debate_id: range(size + 1, size + offered + 1)
                    for debate_id, size in sizes.items()
                },
                seats,
                any_seat=0,
            )
            plan = cheapest_pairs_between(costs)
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

    def _costs_by_panel(
        self,
        role: JudgeRole,
        to_accept: Mapping[JudgeId, Mapping[DebateId, int]],
        offered: Mapping[DebateId, Collection[int]],
        seats: Mapping[JudgeId, Seat],
        *,
        any_seat: int,
    ) -> dict[JudgeId, dict[tuple[DebateId, int], tuple[int, ...]]]:
        """Give what counts against each judge on each debate, at each size offered.

        `to_accept` counts their conflicts on the debates that they can join.
        `any_seat` is what a seat is worth whatever its size, which only matters if
        there are too few for everyone.
        """
        importance = self._importance()
        level_count = len(self._to_hold_by_importance())
        scores_so_far = self._scores_so_far(role, list(offered), seats)
        return {
            judge_id: {
                (debate_id, size): self._cost_to_join(
                    judge_id,
                    debate_id,
                    size=size,
                    any_seat=any_seat,
                    conflicted=conflicted,
                    importance=importance[debate_id],
                    level_count=level_count,
                    score_so_far=scores_so_far[debate_id],
                )
                for debate_id, conflicted in of_judge.items()
                for size in offered[debate_id]
            }
            for judge_id, of_judge in to_accept.items()
        }

    def _choose_chairs(
        self,
        judge_ids: Sequence[JudgeId],
        debate_ids: Sequence[DebateId],
        ruled_out: Collection[tuple[JudgeId, DebateId]],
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
                if (judge_id, debate_id) not in ruled_out
            }
            for judge_id in judge_ids
        }
        return {
            judge_id: Seat(debate_id=debate_id, role=JudgeRole.CHAIR)
            for judge_id, debate_id in cheapest_pairs_between(costs).items()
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
        any_seat: int,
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
                worth=any_seat + importance - size * level_count,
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
                if self.panels.debates[debate_id].status == DebateStatus.TO_BE_HELD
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
        return {
            team_id: times
            for team_id, times in self.records[judge_id].times_judged.items()
            if team_id in self.panels.debates[debate_id].team_ids
        }

    def _passed_over(
        self,
        can_chair: Sequence[JudgeId],
        chairless: Sequence[DebateId],
        chairs: Mapping[JudgeId, Seat],
        seats: Mapping[JudgeId, Seat],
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
                        conflicts=self._conflicts_as_chair(judge_id, debate_id, seats),
                        chair_conflicts_if_swapped=self._chair_conflicts_if_swapped(
                            chair_id,
                            judge_id,
                            chairs,
                            seats,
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
                        conflicts=self._conflicts_as_chair(judge_id, debate_id, seats),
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
        seats: Mapping[JudgeId, Seat],
    ) -> list[Conflict]:
        if judge_id not in chairs:
            return []
        return self._conflicts_as_chair(chair_id, chairs[judge_id].debate_id, seats)

    def _conflicts_as_chair(
        self,
        judge_id: JudgeId,
        debate_id: DebateId,
        seats: Mapping[JudgeId, Seat],
    ) -> list[Conflict]:
        """List the conflicts that a judge would have in the place of a debate's chair."""
        on_debate = sorted(
            other_id
            for other_id, seat in seats.items()
            if seat.debate_id == debate_id and seat.role != JudgeRole.CHAIR
        )
        return self.panels.conflicts_on(judge_id, debate_id, on_debate)


def _list_chaired(seats: Mapping[JudgeId, Seat]) -> set[DebateId]:
    return {seat.debate_id for seat in seats.values() if seat.role == JudgeRole.CHAIR}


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


def debates_by_importance(
    team_ids: Mapping[DebateId, Collection[int]],
    brackets: Mapping[int, int | Fraction],
) -> list[list[DebateId]]:
    """Group debates that are as important as each other, from the most important.

    A debate is more important the higher the brackets of its teams are, added up.
    Those that are as important stay in the order given.
    """
    totals = {
        debate_id: sum(brackets[team_id] for team_id in of_debate)
        for debate_id, of_debate in team_ids.items()
    }
    from_most = sorted(set(totals.values()), reverse=True)
    return [
        [debate_id for debate_id, total in totals.items() if total == most]
        for most in from_most
    ]
