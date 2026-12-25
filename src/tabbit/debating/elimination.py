import collections
import enum
import itertools
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakNotMade
from tabbit.exceptions import TabbitError


@final
class TabbitBreakSizeError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__("A break cannot be of this size.")


@final
class NotReadyToDraw(enum.Enum):
    """Why the debates of a category's round cannot be drawn yet."""

    WRONG_ROUND_COUNT = "wrong_round_count"
    BREAK_NOT_MADE = "break_not_made"
    EARLIER_BREAK_NOT_MADE = "earlier_break_not_made"
    TEAM_CANNOT_BREAK = "team_cannot_break"
    PREVIOUS_ROUND_UNFINISHED = "previous_round_unfinished"


@final
@dataclass(frozen=True, slots=True)
class SeededDebate:
    """A debate of a break, before it is known which teams are in it."""

    seeds: Sequence[int]
    advancing_from: Sequence[int]

    def team_ids(
        self,
        breaking: Mapping[int, int],
        advancing: Mapping[int, Collection[int]],
    ) -> list[int]:
        """Name the teams, given who has each seed and who advanced from each debate."""
        advanced = (advancing[number] for number in self.advancing_from)
        return [
            *(breaking[seed] for seed in self.seeds),
            *itertools.chain.from_iterable(advanced),
        ]


@final
@dataclass(frozen=True, slots=True)
class SeededRound:
    debates: Sequence[SeededDebate]
    advancing_per_debate: int


@final
@dataclass(frozen=True, slots=True)
class ReadyToDraw:
    """The teams of each debate of a category's round, in order of its number."""

    team_ids: Sequence[Sequence[int]]
    advancing_per_debate: int


@final
@dataclass(frozen=True, slots=True)
class BreakSize:
    """A break whose first round has every team, or every team but the best third."""

    team_count: int
    teams_per_debate: int

    def __post_init__(self) -> None:
        is_power_of_two = self.teams_per_debate.bit_count() == 1
        if self.teams_per_debate < 2 or not is_power_of_two:
            raise TabbitBreakSizeError

        first_round_count = self._count_teams_in_first_round()
        waiting_count = self.team_count - first_round_count
        if waiting_count != 0 and waiting_count * 2 != first_round_count:
            raise TabbitBreakSizeError

    def _count_teams_in_first_round(self) -> int:
        first_round_count = self.teams_per_debate
        while first_round_count * 2 <= self.team_count:
            first_round_count *= 2
        return first_round_count

    def rounds(self) -> list[SeededRound]:
        """List the break's rounds, where the best seeds meet as late as they can."""
        waiting_count = self.team_count - self._count_teams_in_first_round()
        first_round = _fold(
            range(waiting_count + 1, self.team_count + 1),
            self.teams_per_debate,
        )
        by_round = [
            [SeededDebate(seeds=seeds, advancing_from=[]) for seeds in first_round],
        ]
        if waiting_count > 0:
            waiting = _fold(range(1, waiting_count + 1), self.teams_per_debate // 2)
            by_round.append(
                [
                    SeededDebate(seeds=seeds, advancing_from=[number])
                    for number, seeds in enumerate(waiting, start=1)
                ],
            )

        while len(by_round[-1]) > 1:
            numbers = range(1, len(by_round[-1]) + 1)
            pairs = _fold(numbers, 2)
            by_round.append(
                [SeededDebate(seeds=[], advancing_from=pair) for pair in pairs],
            )

        *before_final, final_round = by_round
        advancing_per_debate = self.teams_per_debate // 2
        return [
            *(SeededRound(debates, advancing_per_debate) for debates in before_final),
            SeededRound(final_round, advancing_per_debate=1),
        ]

    def count_teams_in_round(
        self,
        *,
        chosen_round_count: int,
        rounds_before: int,
    ) -> int:
        rounds = self.rounds()
        if chosen_round_count != len(rounds):
            return 0
        return len(rounds[rounds_before].debates) * self.teams_per_debate


def _fold(numbers: Iterable[int], group_size: int) -> list[list[int]]:
    """Group numbers so that the lowest are with the highest, each group in order."""
    groups = [[number] for number in numbers]
    while len(groups[0]) < group_size:
        outside_in = zip(groups, reversed(groups), strict=True)
        half = itertools.islice(outside_in, len(groups) // 2)
        groups = [lower + higher for lower, higher in half]
    return [sorted(group) for group in groups]


def plan_break_round(
    size: BreakSize,
    *,
    chosen_round_count: int,
    rounds_before: int,
    is_waiting_for_earlier_break: bool,
    made: BreakNotMade | Break,
    contenders: Collection[int],
    advancing: Mapping[int, Collection[int]],
) -> ReadyToDraw | NotReadyToDraw:
    """Work out the debates of one round of a break, or why it cannot be drawn yet.

    `advancing` has the teams that advanced from each debate of the round before, by
    its number.
    """
    if rounds_before == 0 and is_waiting_for_earlier_break:
        return NotReadyToDraw.EARLIER_BREAK_NOT_MADE

    rounds = size.rounds()
    if chosen_round_count != len(rounds):
        return NotReadyToDraw.WRONG_ROUND_COUNT

    match made:
        case BreakNotMade():
            return NotReadyToDraw.BREAK_NOT_MADE
        case Break():
            breaking = dict(enumerate(made.team_ids, start=1))
        case _:  # pragma: no cover
            assert_never(made)

    if rounds_before == 0 and not set(made.team_ids).issubset(contenders):
        return NotReadyToDraw.TEAM_CANNOT_BREAK
    if rounds_before > 0 and len(advancing) < len(rounds[rounds_before - 1].debates):
        return NotReadyToDraw.PREVIOUS_ROUND_UNFINISHED

    this_round = rounds[rounds_before]
    return ReadyToDraw(
        team_ids=[
            debate.team_ids(breaking, advancing) for debate in this_round.debates
        ],
        advancing_per_debate=this_round.advancing_per_debate,
    )


@final
class TabbitRoundWithoutCategoryError(TabbitError):
    pass


@final
class TabbitBreakRoundNotReadyError(TabbitError):
    """`not_ready` says why each category cannot be drawn, by category ID."""

    def __init__(self, not_ready: Mapping[int, NotReadyToDraw]) -> None:
        super().__init__("Some of the round's categories cannot be drawn yet.")
        self.not_ready = not_ready


@final
class TabbitTeamInMultipleDebatesError(TabbitError):
    def __init__(self, team_ids: set[int]) -> None:
        super().__init__(f"Teams {team_ids} would be in multiple debates.")
        self.team_ids = team_ids


@final
@dataclass(frozen=True, slots=True)
class UndrawnDebate:
    category_id: int
    number: int
    team_ids: Sequence[int]
    advancing_count: int


def list_undrawn_debates(
    plans: Mapping[int, ReadyToDraw | NotReadyToDraw],
) -> list[UndrawnDebate]:
    """List the debates of a round, by category in the order given, then by number."""
    if len(plans) == 0:
        raise TabbitRoundWithoutCategoryError

    ready: dict[int, ReadyToDraw] = {}
    not_ready: dict[int, NotReadyToDraw] = {}
    for category_id, plan in plans.items():
        match plan:
            case ReadyToDraw():
                ready[category_id] = plan
            case NotReadyToDraw():
                not_ready[category_id] = plan
            case _:  # pragma: no cover
                assert_never(plan)
    if len(not_ready) > 0:
        raise TabbitBreakRoundNotReadyError(not_ready)

    in_multiple_debates = list_teams_in_multiple_debates(ready.values())
    if len(in_multiple_debates) > 0:
        raise TabbitTeamInMultipleDebatesError(in_multiple_debates)
    return [
        UndrawnDebate(category_id, number, team_ids, plan.advancing_per_debate)
        for category_id, plan in ready.items()
        for number, team_ids in enumerate(plan.team_ids, start=1)
    ]


def list_teams_in_multiple_debates(plans: Iterable[ReadyToDraw]) -> set[int]:
    debates = itertools.chain.from_iterable(plan.team_ids for plan in plans)
    times_drawn = collections.Counter(itertools.chain.from_iterable(debates))
    return {team_id for team_id, times in times_drawn.items() if times > 1}
