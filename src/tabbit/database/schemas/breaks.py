from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.team import Team
from tabbit.debating.breaks import Prospect
from tabbit.debating.british_parliamentary import TeamStanding
from tabbit.debating.elimination import NotReadyToDraw
from tabbit.debating.elimination import ReadyToDraw


@final
@dataclass(frozen=True, slots=True)
class EligibleTeam:
    team: Team
    standing: TeamStanding
    prospect: Prospect


@final
@dataclass(frozen=True, slots=True)
class MadeBreak:
    """A break's teams, from the first seed."""

    teams: Sequence[Team]
    follows_standings: bool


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
