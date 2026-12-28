"""Debates that the adjudication core decides, because no panel did."""

import enum
from dataclasses import dataclass
from typing import final

from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitAdvancingCountError
from tabbit.debating.results import TabbitResultError


@final
class TabbitNoReasonError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("A ruling needs a reason.")


@final
@dataclass(frozen=True, slots=True)
class RuledTeamResult:
    """How a team did by a ruling, which gives nobody any points for speaking."""

    has_won: bool


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Ruling:
    """What the adjudication core decided about a debate that no panel did.

    The debate may not have been held or finished, or its ballots may be lost. If nobody
    wins it, it does not count for its teams.
    """

    winning_team_ids: frozenset[int]
    reason: str

    def __post_init__(self) -> None:
        if self.reason.strip() == "":
            raise TabbitNoReasonError

    def team_results[Position: enum.Enum](
        self,
        positions: TeamPositions[Position],
    ) -> dict[int, RuledTeamResult]:
        if len(self.winning_team_ids) == 0:
            return {}
        return {
            team_id: RuledTeamResult(has_won=team_id in self.winning_team_ids)
            for team_id in positions.team_ids.values()
        }

    def check_elimination[Position: enum.Enum](
        self,
        positions: TeamPositions[Position],
        advancing_count: int,
    ) -> None:
        """Check that a ruling names the teams that advance from a debate.

        Raises:
            TabbitTeamNotInDebateError: If a team that it names is not in the debate.
            TabbitAdvancingCountError: If another number of teams should advance.
        """
        positions.check_teams(self.winning_team_ids)
        if len(self.winning_team_ids) != advancing_count:
            raise TabbitAdvancingCountError(advancing_count)
