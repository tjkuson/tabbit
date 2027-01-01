"""The debates of an Australs tournament, and what came of each."""

from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import replace
from fractions import Fraction
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.formats.australs._marks import MarkingScale
from tabbit.debating.formats.australs._results import BallotSet
from tabbit.debating.formats.australs._results import PanelDecision
from tabbit.debating.formats.australs._results import Result
from tabbit.debating.formats.australs._results import TeamResult
from tabbit.debating.formats.australs._sides import Side
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.results import TabbitSidesNotSetError
from tabbit.debating.results import Undecided
from tabbit.debating.roster import Roster
from tabbit.debating.rulings import RuledTeamResult
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import SpeechKind


@final
class TabbitIronPersonError(TabbitResultError):
    def __init__(self, team_ids: Collection[int]) -> None:
        super().__init__(f"Teams {sorted(team_ids)} do not have three speakers.")
        self.team_ids = team_ids


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreliminaryDebate:
    positions: TeamPositions[Side]
    marking: MarkingScale
    outcome: PanelDecision | Ruling | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, PanelDecision):
            self.outcome.ballot_set.check_marks(self.marking)
        if isinstance(self.outcome, Ruling):
            self.positions.check_teams(self.outcome.winning_team_ids)

    def team_results(self) -> dict[int, TeamResult]:
        return _team_results(self.positions, self.outcome)

    def speaker_marks(self, kind: SpeechKind) -> dict[int, Fraction]:
        if isinstance(self.outcome, PanelDecision):
            return self.outcome.speaker_marks(kind)
        else:
            return {}

    def decide(self, result: Result, roster: Roster) -> Self:
        """Decide the debate.

        Raises:
            TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
                spoke for.
            TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate gave
                a ballot.
            TabbitJudgesWithoutBallotError: If a judge who has one did not.
            TabbitNoCastingVoteError: If the votes are level, and nobody is in the
                chair.
            TabbitMarksNotAllowedError: If any marks are not on the scale.
            TabbitTeamNotInDebateError: If a team that a ruling names is not in the
                debate.
        """
        return replace(self, outcome=_settle(result, self.positions, roster))


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebateBeforeToss:
    """A debate whose teams have still to toss a coin for sides."""

    positions: TeamPositions[BracketPlace]
    outcome: Ruling | Undecided = Undecided

    def __post_init__(self) -> None:
        if self.outcome is not Undecided:
            self.outcome.check_elimination(self.positions, advancing_count=1)

    def team_results(self) -> dict[int, RuledTeamResult]:
        if self.outcome is Undecided:
            return {}
        return self.outcome.team_results(self.positions)

    def advancing_team_ids(self) -> list[int]:
        return _list_winners(self.team_results())

    def decide(self, result: Result, _roster: Roster) -> Self:
        """Decide the debate, which a panel cannot do before the teams have sides.

        Raises:
            TabbitSidesNotSetError: If a panel is said to have.
            TabbitTeamNotInDebateError: If a team that a ruling names is not in the
                debate.
            TabbitAdvancingCountError: If a ruling does not name one winner.
        """
        if isinstance(result, BallotSet):
            raise TabbitSidesNotSetError
        return replace(self, outcome=result)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebate:
    positions: TeamPositions[Side]
    marking: MarkingScale
    outcome: PanelDecision | Ruling | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Ruling):
            self.outcome.check_elimination(self.positions, advancing_count=1)
        if isinstance(self.outcome, PanelDecision):
            ballot_set = self.outcome.ballot_set
            ballot_set.check_marks(self.marking)
            speakers = self.positions.by_team(ballot_set.speakers.values)
            iron_person = [
                team_id
                for team_id, of_team in speakers.items()
                if of_team.is_iron_person
            ]
            if len(iron_person) > 0:
                raise TabbitIronPersonError(iron_person)

    def team_results(self) -> dict[int, TeamResult]:
        return _team_results(self.positions, self.outcome)

    def advancing_team_ids(self) -> list[int]:
        return _list_winners(self.team_results())

    def decide(self, result: Result, roster: Roster) -> Self:
        """Decide the debate.

        Raises:
            TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
                spoke for.
            TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate gave
                a ballot.
            TabbitJudgesWithoutBallotError: If a judge who has one did not.
            TabbitNoCastingVoteError: If the votes are level, and nobody is in the
                chair.
            TabbitMarksNotAllowedError: If any marks are not on the scale.
            TabbitIronPersonError: If a team did not have all of its speakers.
            TabbitTeamNotInDebateError: If a team that a ruling names is not in the
                debate.
            TabbitAdvancingCountError: If a ruling does not name one winner.
        """
        return replace(self, outcome=_settle(result, self.positions, roster))


type Debate = PreliminaryDebate | EliminationDebateBeforeToss | EliminationDebate


def _settle(
    result: Result,
    positions: TeamPositions[Side],
    roster: Roster,
) -> PanelDecision | Ruling:
    match result:
        case BallotSet():
            result.check_people(positions, roster)
            return result.settle(roster)
        case Ruling():
            return result
        case _:  # pragma: no cover
            assert_never(result)


def _team_results(
    positions: TeamPositions[Side],
    outcome: PanelDecision | Ruling | Undecided,
) -> dict[int, TeamResult]:
    if isinstance(outcome, PanelDecision):
        return {**positions.by_team(outcome.team_results())}
    elif isinstance(outcome, Ruling):
        return {**outcome.team_results(positions)}
    else:
        return {}


def _list_winners(results: Mapping[int, TeamResult]) -> list[int]:
    return [team_id for team_id, result in results.items() if result.has_won]
