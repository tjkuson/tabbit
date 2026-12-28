"""The debates of a WSDC tournament, and what came of each."""

from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import replace
from typing import final

from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.results import TabbitResultKindError
from tabbit.debating.results import TabbitSidesNotSetError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.results import Undecided
from tabbit.debating.wsdc._results import Forfeit
from tabbit.debating.wsdc._results import PanelDecision
from tabbit.debating.wsdc._results import SettledTeamResult
from tabbit.debating.wsdc._results import TeamResult
from tabbit.debating.wsdc._results import Walkover
from tabbit.debating.wsdc._sides import Side


@final
class TabbitNoWinnerError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("Both teams cannot be absent from an elimination debate.")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreliminaryDebate:
    positions: TeamPositions[Side]
    outcome: PanelDecision | Walkover | Forfeit | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Walkover):
            self.positions.check_teams(self.outcome.absent)
        if isinstance(self.outcome, Forfeit):
            self.positions.check_teams(self.outcome.withdrawn)

    def team_results(self) -> dict[int, TeamResult]:
        if self.outcome is Undecided:
            return {}
        return {**self.outcome.team_results(self.positions)}


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebateBeforeToss:
    """A debate whose teams have still to toss a coin for sides (rules 7.7 and 7.8).

    A team that is absent loses it without one.
    """

    positions: TeamPositions[BracketPlace]
    outcome: Walkover | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Walkover):
            _check_has_winner(self.positions, self.outcome)

    def team_results(self) -> dict[int, SettledTeamResult]:
        if self.outcome is Undecided:
            return {}
        return {**self.outcome.team_results(self.positions)}

    def advancing_team_ids(self) -> list[int]:
        return _list_winners(self.team_results())


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebate:
    positions: TeamPositions[Side]
    outcome: PanelDecision | Walkover | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Walkover):
            _check_has_winner(self.positions, self.outcome)

    def team_results(self) -> dict[int, SettledTeamResult]:
        if self.outcome is Undecided:
            return {}
        return {**self.outcome.team_results(self.positions)}

    def advancing_team_ids(self) -> list[int]:
        return _list_winners(self.team_results())


type Debate = PreliminaryDebate | EliminationDebateBeforeToss | EliminationDebate


def decide(debate: Debate, result: object) -> Debate:
    """Decide a debate by a result, which can be from any format.

    Raises:
        TabbitResultKindError: If the result is from another format.
        TabbitSidesNotSetError: If a panel is said to have decided the debate before
            the toss for sides.
        TabbitTeamWithdrewError: If the debate is a forfeit.
        TabbitTeamNotInDebateError: If a team that was absent is not in the debate.
        TabbitNoWinnerError: If both teams were absent from an elimination debate.
    """
    match debate, result:
        case PreliminaryDebate(outcome=Forfeit()), PanelDecision() | Walkover():
            raise TabbitTeamWithdrewError
        case EliminationDebateBeforeToss(), PanelDecision():
            raise TabbitSidesNotSetError
        case EliminationDebateBeforeToss(), Walkover():
            return replace(debate, outcome=result)
        case PreliminaryDebate() | EliminationDebate(), PanelDecision() | Walkover():
            return replace(debate, outcome=result)
        case _:
            raise TabbitResultKindError


def _list_winners(results: Mapping[int, SettledTeamResult]) -> list[int]:
    return [team_id for team_id, result in results.items() if result.has_won]


def _check_has_winner(
    positions: TeamPositions[Side] | TeamPositions[BracketPlace],
    walkover: Walkover,
) -> None:
    positions.check_teams(walkover.absent)
    if len(_list_winners(walkover.team_results(positions))) == 0:
        raise TabbitNoWinnerError
