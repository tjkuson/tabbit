from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.database.schemas.breaks import BreakDebate
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating import formats
from tabbit.debating.formats import Ballots
from tabbit.debating.formats import ResultKind
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.positions import BracketPlace
from tabbit.debating.results import Undecided
from tabbit.debating.roster import Roster
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rulings import Ruling

NotInBreak = sentinel("NotInBreak")


@final
@dataclass(frozen=True, slots=True)
class DebateDetails:
    """A debate, and what the pages and rules need to know about it."""

    id: int
    round: Round
    room: Room
    teams: Mapping[formats.AnyPosition, TeamDetails]
    judge_roles: Mapping[JudgeId, JudgeRole]
    debate: formats.Debate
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
    def roster(self) -> Roster:
        return Roster(
            speaker_ids={team.id: team.speaker_ids for team in self.teams.values()},
            judge_roles=self.judge_roles,
        )

    @property
    def results_taken(self) -> list[ResultKind]:
        """List the kinds of result that the debate takes as it is now.

        Before a toss, the teams have no sides for a ballot to be about.
        """
        kinds = self.round.format.results_taken(self.round.kind)
        if self.is_forfeit:
            return []
        elif self.debate.positions.kind is BracketPlace:
            return [kind for kind in kinds if kind.ballots == Ballots.NOBODY]
        else:
            return kinds

    @property
    def is_decided(self) -> bool:
        return self.debate.outcome is not Undecided

    @property
    def withdrawn_ids(self) -> AbstractSet[int]:
        """Give the teams whose withdrawal makes the debate a forfeit, if it is one."""
        outcome = self.debate.outcome
        if outcome is Undecided:
            return frozenset()
        match outcome:
            case wsdc.Forfeit(withdrawn=withdrawn):
                return withdrawn
            case (
                british_parliamentary.PreliminaryResult()
                | british_parliamentary.EliminationResult()
                | wsdc.PanelDecision()
                | wsdc.Walkover()
                | australs.PanelDecision()
                | Ruling()
            ):
                return frozenset()
            case _:  # pragma: no cover
                assert_never(outcome)

    @property
    def is_forfeit(self) -> bool:
        return len(self.withdrawn_ids) > 0

    @property
    def result(self) -> formats.Result | Undecided:
        """Give the result that somebody entered, which a forfeit does not need."""
        match self.debate.outcome:
            case wsdc.Forfeit():
                return Undecided
            case australs.PanelDecision(ballot_set=ballot_set):
                return ballot_set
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
