from collections.abc import Mapping
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.breaks import BreakDebate
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating import debates
from tabbit.debating import wsdc
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import DebateStatus

NotInBreak = sentinel("NotInBreak")


@final
@dataclass(frozen=True, slots=True)
class DebateDetails:
    """A debate, and what the pages and rules need to know about it."""

    id: int
    round: Round
    room: Room
    teams: Mapping[debates.AnyPosition, TeamDetails]
    judge_roles: Mapping[JudgeId, JudgeRole]
    debate: debates.Debate
    break_debate: BreakDebate | NotInBreak
    revision: int

    @property
    def status(self) -> DebateStatus:
        if self.is_forfeit:
            return DebateStatus.FORFEITED
        elif self.has_result:
            return DebateStatus.HELD
        else:
            return DebateStatus.TO_BE_HELD

    @property
    def is_decided(self) -> bool:
        return self.debate.outcome is not Undecided

    @property
    def is_forfeit(self) -> bool:
        return isinstance(self.debate.outcome, wsdc.Forfeit)

    @property
    def result(self) -> debates.Result | Undecided:
        """Give the result that somebody entered, which a forfeit does not need."""
        match self.debate.outcome:
            case wsdc.Forfeit():
                return Undecided
            case _:
                return self.debate.outcome

    @property
    def has_result(self) -> bool:
        return self.result is not Undecided


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ListDebatesQuery:
    tournament_id: int
    round_id: int | None
    break_category_id: int | None
    team_id: int | None
    judge_id: int | None
