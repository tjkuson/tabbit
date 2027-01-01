import collections
import enum
import itertools
import operator
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating.teams import NoInstitution
from tabbit.exceptions import TabbitError


@final
class TabbitTooFewContendersError(TabbitError):
    def __init__(self, contender_count: int) -> None:
        super().__init__(f"Only {contender_count} teams can break.")
        self.contender_count = contender_count


@final
class TabbitTagRuleError(TabbitError):
    pass


@final
class MultipleBreaks(enum.Enum):
    """Whether a team that breaks in an earlier category can break in this one too."""

    ALLOWED = "allowed"
    FORBIDDEN = "forbidden"


@final
class Speakers(enum.Enum):
    """How many of a team's speakers need one of a category's tags."""

    EVERY = "every"
    ONLY_SOME = "only_some"


@final
@dataclass(frozen=True, slots=True)
class EveryTeam:
    @property
    def tag_ids(self) -> frozenset[int]:
        return frozenset()

    def is_met_by(self, _tag_ids_of_each_speaker: Collection[Collection[int]]) -> bool:
        return True


@final
@dataclass(frozen=True, slots=True)
class TagRule:
    speakers: Speakers
    tag_ids: frozenset[int]

    def __post_init__(self) -> None:
        if len(self.tag_ids) == 0:
            raise TabbitTagRuleError

    def is_met_by(self, tag_ids_of_each_speaker: Collection[Collection[int]]) -> bool:
        has_tag = [
            not self.tag_ids.isdisjoint(tag_ids) for tag_ids in tag_ids_of_each_speaker
        ]
        match self.speakers:
            case Speakers.EVERY:
                return len(has_tag) > 0 and all(has_tag)
            case Speakers.ONLY_SOME:
                return any(has_tag) and not all(has_tag)
            case _:  # pragma: no cover
                assert_never(self.speakers)


type Eligibility = EveryTeam | TagRule


@final
@dataclass(frozen=True, slots=True)
class Contender:
    pass


@final
@dataclass(frozen=True, slots=True)
class Excluded:
    pass


@final
@dataclass(frozen=True, slots=True)
class BreaksEarlier:
    """The team breaks in an earlier category, and this one forbids multiple breaks."""

    category_id: int


@final
@dataclass(frozen=True, slots=True)
class Withdrew:
    """The team left the tournament before all of its preliminary debates."""


def prospect_of[Reason](
    team_id: int,
    *,
    excluded: Collection[int],
    ruled_out: Mapping[int, Reason],
    breaks_earlier: Mapping[int, int],
) -> Contender | Excluded | BreaksEarlier | Reason:
    """Say whether a team can break in a category.

    `ruled_out` has the reasons that keep teams out of every category, by team ID.
    `breaks_earlier` has the earliest category keeping each team out.
    """
    if team_id in excluded:
        return Excluded()
    if team_id in ruled_out:
        return ruled_out[team_id]
    if team_id in breaks_earlier:
        return BreaksEarlier(category_id=breaks_earlier[team_id])
    return Contender()


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class RankedContender:
    """A team that can break, and what decides whether it does.

    The points are its team points, or its wins if the format has none.
    """

    team_id: int
    rank: int
    points: int
    institution_id: int | NoInstitution


@final
@dataclass(frozen=True, slots=True)
class BestTeams:
    """The best teams break, wherever they are from."""

    def choose(
        self,
        in_order: Sequence[RankedContender],
        size: int,
    ) -> list[RankedContender]:
        """Choose who breaks, from the best. The contenders are from the best too."""
        return [*in_order[:size]]


@final
class TabbitInstitutionCapError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__(
            "At least one team from an institution has to be able to break."
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class InstitutionCap:
    """Only so many teams from an institution break, by the constitution of Australs.

    `most_teams` is for a break of up to 16 teams. Another can break for every 8 teams
    above that. A team that would not have broken without the cap takes the place of
    one over it if it has enough wins, and nobody from its institution breaks. If there
    are too few of those, the best of the teams over the cap break after all.
    """

    most_teams: int
    wins_to_replace: int

    def __post_init__(self) -> None:
        if self.most_teams < 1:
            raise TabbitInstitutionCapError

    def for_size(self, size: int) -> int:
        return self.most_teams + max(0, size - 16) // 8

    def choose(
        self,
        in_order: Sequence[RankedContender],
        size: int,
    ) -> list[RankedContender]:
        """Choose who breaks, from the best. The contenders are from the best too."""
        breaking = []
        over_cap = []
        teams_from = collections.Counter[int]()
        for contender in in_order[:size]:
            institution_id = contender.institution_id
            if institution_id is NoInstitution:
                breaking.append(contender)
            elif teams_from[institution_id] < self.for_size(size):
                teams_from[institution_id] += 1
                breaking.append(contender)
            else:
                over_cap.append(contender)

        replacements = []
        for contender in in_order[size:]:
            institution_id = contender.institution_id
            if contender.points < self.wins_to_replace:
                continue
            if institution_id is NoInstitution:
                replacements.append(contender)
            elif teams_from[institution_id] == 0:
                teams_from[institution_id] += 1
                replacements.append(contender)

        chosen = {
            contender.team_id
            for contender in [*breaking, *replacements, *over_cap][:size]
        }
        return [contender for contender in in_order if contender.team_id in chosen]


type BreakRule = BestTeams | InstitutionCap


@final
@dataclass(frozen=True, slots=True)
class BreakNotMade:
    pass


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Break:
    """Who breaks in a category, from the first seed.

    `passed_over_ids` has the teams that the break rule keeps out, although one that
    comes after them breaks. `ties` has each group of level teams that the tab director chose
    between, in the order chosen.
    """

    team_ids: Sequence[int]
    passed_over_ids: Sequence[int]
    ties: Sequence[Sequence[int]]


@final
@dataclass(frozen=True, slots=True)
class UndecidedTies:
    """Groups of level teams whose order the tab director has yet to choose.

    Who breaks, or their seeds, depends on it.
    """

    ties: Sequence[Sequence[int]]


type BreakProposal = Break | UndecidedTies


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class BreakStandings:
    """The teams that can break in a category, from the best, and how many do."""

    contenders: Sequence[RankedContender]
    rule: BreakRule
    size: int

    def propose(self, choices: Sequence[Sequence[int]]) -> BreakProposal:
        """Work out who breaks if the tab director has put level teams in some orders.

        Each choice is an order for teams that were level with each other. It counts for
        those of them that still are.

        Raises:
            TabbitTooFewContendersError: If fewer teams can break than the size.
        """
        if len(self.contenders) < self.size:
            raise TabbitTooFewContendersError(len(self.contenders))
        by_choice = [team_id for choice in choices for team_id in choice]
        in_order = _put_in_order(self.contenders, by_choice)
        chosen = self.rule.choose(in_order, self.size)
        ties = [tie for tie in _list_ties(in_order) if self._matters(tie, in_order)]
        undecided = [
            tie
            for tie in ties
            if not any(set(tie).issubset(choice) for choice in choices)
        ]
        if len(undecided) > 0:
            return UndecidedTies(undecided)

        return Break(
            team_ids=[contender.team_id for contender in chosen],
            passed_over_ids=_list_passed_over(in_order, chosen, ties),
            ties=ties,
        )

    def is_followed_by(self, made: Break) -> bool:
        """Say whether the same teams would break by the standings as they are now."""
        if len(self.contenders) < self.size:
            return False
        proposal = self.propose(made.ties)
        match proposal:
            case Break(team_ids=team_ids):
                return [*team_ids] == [*made.team_ids]
            case UndecidedTies():
                return False
            case _:  # pragma: no cover
                assert_never(proposal)

    def _matters(self, tie: Sequence[int], in_order: Sequence[RankedContender]) -> bool:
        """Say whether another order of some level teams would change the break.

        It is enough to put each of them first, and then last. If no team gains by being
        first, at most one of them breaks, whatever the order. All that can then matter
        is whether that team is among the best, or comes after them.
        """
        chosen = self.rule.choose(in_order, self.size)
        orders = [
            order
            for team_id in tie
            for order in (
                [team_id],
                [*(other_id for other_id in tie if other_id != team_id), team_id],
            )
        ]
        return any(
            self.rule.choose(_put_in_order(in_order, order), self.size) != chosen
            for order in orders
        )


def _put_in_order(
    contenders: Iterable[RankedContender],
    team_ids: Sequence[int],
) -> list[RankedContender]:
    """List contenders from the best, with some teams first among those level with them.

    The rest keep their order.
    """
    places = {team_id: place for place, team_id in enumerate(team_ids)}

    def place(contender: RankedContender) -> tuple[int, int]:
        return contender.rank, places.get(contender.team_id, len(places))

    return sorted(contenders, key=place)


def _list_passed_over(
    in_order: Sequence[RankedContender],
    breaking: Sequence[RankedContender],
    ties: Sequence[Collection[int]],
) -> list[int]:
    """List the teams that do not break, although one that comes after them does.

    They include a team that is level with the last to break, and that no order of the
    level teams would have let in. `ties` has the groups whose order matters.
    """
    last = breaking[-1]
    before_last = in_order[: in_order.index(last)]
    never_let_in = [
        contender
        for contender in in_order
        if contender.rank == last.rank
        and not any(contender.team_id in tie for tie in ties)
    ]
    return [
        contender.team_id
        for contender in in_order
        if contender not in breaking
        and (contender in before_last or contender in never_let_in)
    ]


def _list_ties(in_order: Iterable[RankedContender]) -> list[list[int]]:
    """List the groups of teams that share a rank. The contenders are from the best."""
    levels = [
        [contender.team_id for contender in level]
        for _, level in itertools.groupby(in_order, key=operator.attrgetter("rank"))
    ]
    return [level for level in levels if len(level) > 1]
