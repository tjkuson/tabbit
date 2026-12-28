import collections
import enum
import itertools
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakNotMade
from tabbit.debating.teams import TabbitTeamInMultipleDebatesError
from tabbit.exceptions import TabbitError


@final
class TabbitBreakSizeError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__("A break cannot be of this size.")


@final
class BracketKind(enum.Enum):
    """How many of the teams in a debate advance, in every round before a final."""

    TWO_OF_FOUR = "two_of_four"
    ONE_OF_TWO = "one_of_two"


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
class Bracket:
    """The rounds of a break, where the best seeds meet as late as they can."""

    rounds: Sequence[SeededRound]
    teams_per_debate: int

    @classmethod
    def of(cls, kind: BracketKind, team_count: int) -> Self:
        """Plan the break of this many teams.

        Raises:
            TabbitBreakSizeError: If no break of the kind is of this size.
        """
        match kind:
            case BracketKind.TWO_OF_FOUR:
                return cls(rounds=_plan_fours(team_count), teams_per_debate=4)
            case BracketKind.ONE_OF_TWO:
                return cls(rounds=_plan_twos(team_count), teams_per_debate=2)
            case _:  # pragma: no cover
                assert_never(kind)

    @property
    def team_count(self) -> int:
        debates = itertools.chain.from_iterable(
            round_.debates for round_ in self.rounds
        )
        return sum(len(debate.seeds) for debate in debates)

    def count_teams_in_round(
        self,
        *,
        chosen_round_count: int,
        rounds_before: int,
    ) -> int:
        if chosen_round_count != len(self.rounds):
            return 0
        return len(self.rounds[rounds_before].debates) * self.teams_per_debate


def _plan_fours(team_count: int) -> list[SeededRound]:
    """Plan a break where two teams of the four in a debate advance.

    The first round has every team, or every team but the best third.
    """
    first_round_count = 4
    while first_round_count * 2 <= team_count:
        first_round_count *= 2
    waiting_count = team_count - first_round_count
    if waiting_count not in {0, first_round_count // 2}:
        raise TabbitBreakSizeError

    first_round = _fold(range(waiting_count + 1, team_count + 1), 4)
    by_round = [[SeededDebate(seeds=seeds, advancing_from=[]) for seeds in first_round]]
    if waiting_count > 0:
        waiting = _fold(range(1, waiting_count + 1), 2)
        by_round.append(
            [
                SeededDebate(seeds=seeds, advancing_from=[number])
                for number, seeds in enumerate(waiting, start=1)
            ],
        )
    return _play_out(by_round, advancing_per_debate=2)


def _plan_twos(team_count: int) -> list[SeededRound]:
    """Plan a break where one team of the two in a debate advances.

    The best seeds miss the first round if the teams do not fill it. Whoever wins one
    of its debates takes the place of the debate's better seed (rule 7.5).
    """
    if team_count < 2:
        raise TabbitBreakSizeError

    places = 1
    while places * 2 < team_count:
        places *= 2
    waiting_count = places * 2 - team_count
    first_round = [
        SeededDebate(seeds=seeds, advancing_from=[])
        for seeds in _fold(range(waiting_count + 1, team_count + 1), 2)
    ]
    if waiting_count == 0:
        return _play_out([first_round], advancing_per_debate=1)

    second_round = [
        SeededDebate(
            seeds=[place for place in pair if place <= waiting_count],
            advancing_from=[
                place - waiting_count for place in pair if place > waiting_count
            ],
        )
        for pair in _fold(range(1, places + 1), 2)
    ]
    return _play_out([first_round, second_round], advancing_per_debate=1)


def _play_out(
    opening_rounds: Sequence[Sequence[SeededDebate]],
    *,
    advancing_per_debate: int,
) -> list[SeededRound]:
    """Add rounds between the teams that advance, up to a final with one winner."""
    rounds = [*opening_rounds]
    while len(rounds[-1]) > 1:
        numbers = range(1, len(rounds[-1]) + 1)
        rounds.append(
            [SeededDebate(seeds=[], advancing_from=pair) for pair in _fold(numbers, 2)],
        )
    *before_final, final = rounds
    return [
        *(SeededRound(debates, advancing_per_debate) for debates in before_final),
        SeededRound(final, advancing_per_debate=1),
    ]


def _fold(numbers: Iterable[int], group_size: int) -> list[list[int]]:
    """Group numbers so that the lowest are with the highest, each group in order."""
    groups = [[number] for number in numbers]
    while len(groups[0]) < group_size:
        outside_in = zip(groups, reversed(groups), strict=True)
        half = itertools.islice(outside_in, len(groups) // 2)
        groups = [lower + higher for lower, higher in half]
    return [sorted(group) for group in groups]


def plan_break_round(
    bracket: Bracket,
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

    rounds = bracket.rounds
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
