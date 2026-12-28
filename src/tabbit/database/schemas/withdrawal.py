from dataclasses import dataclass
from typing import final


@final
@dataclass(frozen=True, slots=True)
class Withdrawal:
    team_id: int
    round_id: int
