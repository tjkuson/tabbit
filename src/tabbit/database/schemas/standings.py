from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.team import Team
from tabbit.debating.british_parliamentary import Standing


@final
@dataclass(frozen=True, slots=True)
class TeamStanding:
    """Schema for a team with its standing."""

    team: Team
    standing: Standing
