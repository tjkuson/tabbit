from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.team import Team
from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakNotMade
from tabbit.debating.elimination import NotReadyToDraw
from tabbit.debating.elimination import ReadyToDraw
from tabbit.debating.formats import Prospect
from tabbit.debating.standings import TeamStanding


@final
@dataclass(frozen=True, slots=True)
class EligibleTeam:
    """A team that is eligible for a category, and whether it can break there."""

    team: Team
    standing: TeamStanding
    prospect: Prospect


@final
@dataclass(frozen=True, slots=True)
class MadeBreak:
    """A break as it was made, and whether the standings would still give it."""

    record: Break
    follows_standings: bool


@final
@dataclass(frozen=True, slots=True)
class OvertakenBreak:
    """A break that the standings would no longer give."""

    category: BreakCategory
    made: Break


@final
@dataclass(frozen=True, slots=True)
class CategoryBreak:
    """The teams that are eligible for a category, from the best, and its break."""

    eligible: Sequence[EligibleTeam]
    made: MadeBreak | BreakNotMade


@final
@dataclass(frozen=True, slots=True)
class BreakDebate:
    debate_id: int
    break_category_id: int
    round_id: int
    number: int
    advancing_count: int


@final
@dataclass(frozen=True, slots=True)
class PlannedCategory:
    category: BreakCategory
    plan: ReadyToDraw | NotReadyToDraw
