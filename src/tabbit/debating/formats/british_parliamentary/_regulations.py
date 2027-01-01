from dataclasses import dataclass
from typing import final

from tabbit.debating.breaks import BestTeams
from tabbit.debating.rounds import DrawnRoundByRound


@final
@dataclass(frozen=True, slots=True)
class Regulations:
    """The rules leave a British Parliamentary tournament nothing to choose."""

    @property
    def break_rule(self) -> BestTeams:
        return BestTeams()

    def draw_schedule(self, _team_count: int) -> DrawnRoundByRound:
        return DrawnRoundByRound(seeded_rounds=0)
