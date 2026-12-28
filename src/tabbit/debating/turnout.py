from dataclasses import dataclass
from typing import final

from tabbit.exceptions import TabbitError


@final
class TabbitTeamCountError(TabbitError):
    def __init__(self, team_count: int, teams_per_debate: int) -> None:
        super().__init__(
            f"Debates of {teams_per_debate} cannot be filled with {team_count} teams.",
        )
        self.team_count = team_count
        self.teams_per_debate = teams_per_debate


@final
@dataclass(frozen=True, slots=True)
class Turnout:
    teams: int
    teams_per_debate: int

    @property
    def full_debates(self) -> int:
        return self.teams // self.teams_per_debate

    @property
    def spare_teams(self) -> int:
        return self.teams % self.teams_per_debate

    @property
    def missing_teams(self) -> int:
        """How many more teams would give the spare ones a full debate."""
        return -self.teams % self.teams_per_debate

    @property
    def can_be_drawn(self) -> bool:
        return self.full_debates > 0 and self.spare_teams == 0

    def check(self) -> None:
        if not self.can_be_drawn:
            raise TabbitTeamCountError(self.teams, self.teams_per_debate)
