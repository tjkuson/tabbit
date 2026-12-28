"""The debates of a WSDC tournament, and what came of each."""

from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import replace
from fractions import Fraction
from typing import Self
from typing import final

from tabbit.debating.formats.wsdc._results import Forfeit
from tabbit.debating.formats.wsdc._results import PanelDecision
from tabbit.debating.formats.wsdc._results import Result
from tabbit.debating.formats.wsdc._results import SettledTeamResult
from tabbit.debating.formats.wsdc._results import TeamResult
from tabbit.debating.formats.wsdc._results import Walkover
from tabbit.debating.formats.wsdc._sides import Side
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.results import TabbitSidesNotSetError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.results import Undecided
from tabbit.debating.roster import Roster
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import SpeechKind


@final
class TabbitNoWinnerError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("Both teams cannot be absent from an elimination debate.")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreliminaryDebate:
    positions: TeamPositions[Side]
    outcome: Result | Forfeit | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Walkover):
            self.positions.check_teams(self.outcome.absent)
        if isinstance(self.outcome, Forfeit):
            self.positions.check_teams(self.outcome.withdrawn)
        if isinstance(self.outcome, Ruling):
            self.positions.check_teams(self.outcome.winning_team_ids)

    def team_results(self) -> dict[int, TeamResult]:
        if self.outcome is Undecided:
            return {}
        return {**self.outcome.team_results(self.positions)}

    def speaker_marks(self, kind: SpeechKind) -> dict[int, Fraction]:
        if isinstance(self.outcome, PanelDecision):
            return self.outcome.speaker_marks(kind)
        else:
            return {}

    def decide(self, result: Result, roster: Roster) -> Self:
        """Decide the debate.

        Raises:
            TabbitTeamWithdrewError: If the debate is a forfeit.
            TabbitTeamNotInDebateError: If a team that was absent, or that a ruling
                names, is not in the debate.
            TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
                spoke for.
            TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate gave
                a ballot, or was absent and was not so by its last result.
            TabbitJudgesWithoutBallotError: If a judge who has one did neither.
        """
        if isinstance(self.outcome, Forfeit):
            raise TabbitTeamWithdrewError
        _check_people(result, self.positions, roster, before=self.outcome)
        return replace(self, outcome=result)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebateBeforeToss:
    """A debate whose teams have still to toss a coin for sides (rules 7.7 and 7.8).

    A team that is absent loses it without one.
    """

    positions: TeamPositions[BracketPlace]
    outcome: Walkover | Ruling | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Walkover):
            _check_has_winner(self.positions, self.outcome)
        if isinstance(self.outcome, Ruling):
            self.outcome.check_elimination(self.positions, advancing_count=1)

    def team_results(self) -> dict[int, SettledTeamResult]:
        if self.outcome is Undecided:
            return {}
        return {**self.outcome.team_results(self.positions)}

    def advancing_team_ids(self) -> list[int]:
        return _list_winners(self.team_results())

    def decide(self, result: Result, _roster: Roster) -> Self:
        """Decide the debate.

        Raises:
            TabbitSidesNotSetError: If a panel is said to have decided the debate.
            TabbitTeamNotInDebateError: If a team that was absent, or that a ruling
                names, is not in the debate.
            TabbitNoWinnerError: If both teams were absent.
            TabbitAdvancingCountError: If a ruling does not name one winner.
        """
        if isinstance(result, PanelDecision):
            raise TabbitSidesNotSetError
        return replace(self, outcome=result)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebate:
    positions: TeamPositions[Side]
    outcome: Result | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Walkover):
            _check_has_winner(self.positions, self.outcome)
        if isinstance(self.outcome, Ruling):
            self.outcome.check_elimination(self.positions, advancing_count=1)

    def team_results(self) -> dict[int, SettledTeamResult]:
        if self.outcome is Undecided:
            return {}
        return {**self.outcome.team_results(self.positions)}

    def advancing_team_ids(self) -> list[int]:
        return _list_winners(self.team_results())

    def decide(self, result: Result, roster: Roster) -> Self:
        """Decide the debate.

        Raises:
            TabbitTeamNotInDebateError: If a team that was absent, or that a ruling
                names, is not in the debate.
            TabbitNoWinnerError: If both teams were absent.
            TabbitAdvancingCountError: If a ruling does not name one winner.
            TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
                spoke for.
            TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate gave
                a ballot, or was absent and was not so by its last result.
            TabbitJudgesWithoutBallotError: If a judge who has one did neither.
        """
        _check_people(result, self.positions, roster, before=self.outcome)
        return replace(self, outcome=result)


type Debate = PreliminaryDebate | EliminationDebateBeforeToss | EliminationDebate


def _check_people(
    result: Result,
    positions: TeamPositions[Side],
    roster: Roster,
    before: Result | Undecided,
) -> None:
    if isinstance(result, PanelDecision):
        absent_before = (
            before.absent if isinstance(before, PanelDecision) else frozenset()
        )
        result.check_people(positions, roster, absent_before)


def _list_winners(results: Mapping[int, SettledTeamResult]) -> list[int]:
    return [team_id for team_id, result in results.items() if result.has_won]


def _check_has_winner(
    positions: TeamPositions[Side] | TeamPositions[BracketPlace],
    walkover: Walkover,
) -> None:
    positions.check_teams(walkover.absent)
    if len(_list_winners(walkover.team_results(positions))) == 0:
        raise TabbitNoWinnerError
