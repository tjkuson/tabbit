import enum
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import assert_never
from typing import final

from tabbit.exceptions import TabbitError


@final
class TabbitBreakNotFromStandingsError(TabbitError):
    pass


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
class TooManySubstitutes:
    """The format's rules keep the team out, as it has given too many of them."""


@final
@dataclass(frozen=True, slots=True)
class Withdrew:
    """The team left the tournament before all of its preliminary debates."""


type RuledOut = TooManySubstitutes | Withdrew

type Prospect = Contender | Excluded | RuledOut | BreaksEarlier


def prospect_of(
    team_id: int,
    *,
    excluded: Collection[int],
    ruled_out: Mapping[int, RuledOut],
    breaks_earlier: Mapping[int, int],
) -> Prospect:
    """Say whether a team can break in a category.

    `ruled_out` has the reasons that the format's rules keep teams out, by team ID.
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
@dataclass(frozen=True, slots=True)
class BreakNotMade:
    pass


@final
@dataclass(frozen=True, slots=True)
class Break:
    """The teams that break in a category, from the first seed."""

    team_ids: Sequence[int]

    @classmethod
    def make(
        cls,
        team_ids: Sequence[int],
        contender_ranks: Mapping[int, int],
        size: int,
    ) -> Self:
        if len(contender_ranks) < size:
            raise TabbitTooFewContendersError(len(contender_ranks))
        made = cls(team_ids)
        if not made.follows(contender_ranks, size):
            raise TabbitBreakNotFromStandingsError
        return made

    def follows(self, contender_ranks: Mapping[int, int], size: int) -> bool:
        """Say whether these are the best contenders, from the best.

        Teams that share a rank can be in any order.
        """
        best = sorted(contender_ranks.values())[:size]
        has_each_team_once = len(set(self.team_ids)) == len(self.team_ids)
        return (
            has_each_team_once
            and len(best) == size
            and [contender_ranks.get(team_id) for team_id in self.team_ids] == best
        )
