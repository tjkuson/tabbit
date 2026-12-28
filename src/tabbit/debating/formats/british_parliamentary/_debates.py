import enum
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import replace
from fractions import Fraction
from typing import ClassVar
from typing import Self
from typing import final

from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitAdvancingCountError
from tabbit.debating.results import TabbitResultError
from tabbit.debating.results import Undecided
from tabbit.debating.roster import Roster
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.speeches import best_of_each


@final
class TabbitTiedTeamsError(TabbitResultError):
    """Each tie has the positions of the teams that are level with each other."""

    def __init__(self, ties: Sequence[Sequence[Position]]) -> None:
        super().__init__("Two teams cannot have the same total points.")
        self.ties = ties


@final
class TabbitRankingNotInPointsError(TabbitResultError):
    """The teams' points put them in another order, which `by_points` has."""

    def __init__(self, by_points: Sequence[Position]) -> None:
        super().__init__("A team that is placed above another has more total points.")
        self.by_points = by_points


@final
class TabbitNobodyWinsError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("A preliminary debate ranks its teams, so nobody wins it.")


@final
class Position(enum.Enum):
    OPENING_GOVERNMENT = "opening_government"
    OPENING_OPPOSITION = "opening_opposition"
    CLOSING_GOVERNMENT = "closing_government"
    CLOSING_OPPOSITION = "closing_opposition"


@final
@dataclass(frozen=True, slots=True)
class Speech:
    allowed_points: ClassVar = range(50, 101)

    speaker_id: int
    points: int

    def __post_init__(self) -> None:
        if self.points not in self.allowed_points:
            raise TabbitResultError("Points must be a whole number from 50 to 100.")


@final
@dataclass(frozen=True, slots=True)
class TeamResult:
    team_points: int
    speaker_points: int

    @property
    def rank(self) -> int:
        return len(Position) - self.team_points


@final
@dataclass(frozen=True, slots=True)
class PreliminaryResult:
    """What the judges decided, with each team's speeches in speaking order."""

    speeches: ByPosition[Position, tuple[Speech, Speech]]

    def __post_init__(self) -> None:
        level: dict[int, list[Position]] = {}
        for position, points in self._speaker_points().items():
            level.setdefault(points, []).append(position)
        ties = [tied for tied in level.values() if len(tied) > 1]
        if len(ties) > 0:
            raise TabbitTiedTeamsError(ties)

    @classmethod
    def handed_in(
        cls,
        ranking: Sequence[Position],
        speeches: ByPosition[Position, tuple[Speech, Speech]],
    ) -> Self:
        """Read a paper ballot, which ranks the teams as well as giving points.

        If they disagree, the judges or whoever typed the ballot made a mistake.

        Raises:
            TabbitTiedTeamsError: If two teams have the same total points.
            TabbitRankingNotInPointsError: If the points put the teams in another order.
        """
        result = cls(speeches=speeches)
        if result.ranking != [*ranking]:
            raise TabbitRankingNotInPointsError(result.ranking)
        return result

    @property
    def ranking(self) -> list[Position]:
        """List the teams' positions from first place to last."""
        speaker_points = self._speaker_points()
        return sorted(speaker_points, key=speaker_points.__getitem__, reverse=True)

    def _speaker_points(self) -> Mapping[Position, int]:
        return {
            position: first.points + second.points
            for position, (first, second) in self.speeches.values.items()
        }

    def team_results(self) -> Mapping[Position, TeamResult]:
        """Give each team a point for every team that it beat."""
        speaker_points = self._speaker_points()
        return {
            position: TeamResult(
                team_points=sum(points > other for other in speaker_points.values()),
                speaker_points=points,
            )
            for position, points in speaker_points.items()
        }

    def best_points(self) -> dict[int, Fraction]:
        """Give each speaker the points of their best speech.

        A speaker may give both of their team's speeches.
        """
        return best_of_each(
            (speech.speaker_id, Fraction(speech.points))
            for pair in self.speeches.values.values()
            for speech in pair
        )


@final
@dataclass(frozen=True, slots=True)
class EliminationResult:
    advancing: frozenset[Position]


type Result = PreliminaryResult | EliminationResult | Ruling


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreliminaryDebate:
    positions: TeamPositions[Position]
    outcome: PreliminaryResult | Ruling | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Ruling) and len(self.outcome.winning_team_ids) > 0:
            raise TabbitNobodyWinsError

    def team_results(self) -> dict[int, TeamResult]:
        if isinstance(self.outcome, PreliminaryResult):
            return self.positions.by_team(self.outcome.team_results())
        else:
            return {}

    def speaker_marks(self, kind: SpeechKind) -> dict[int, Fraction]:
        if isinstance(self.outcome, PreliminaryResult) and kind != SpeechKind.REPLY:
            return self.outcome.best_points()
        else:
            return {}

    def decide(self, result: PreliminaryResult | Ruling, roster: Roster) -> Self:
        """Decide the debate.

        Raises:
            TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
                spoke for.
            TabbitNobodyWinsError: If a ruling says that a team wins.
        """
        if isinstance(result, PreliminaryResult):
            for position, pair in result.speeches.values.items():
                roster.check_speakers(
                    self.positions.team_ids[position],
                    [speech.speaker_id for speech in pair],
                )
        return replace(self, outcome=result)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebate:
    positions: TeamPositions[Position]
    advancing_count: int
    outcome: EliminationResult | Ruling | Undecided = Undecided

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Ruling):
            self.outcome.check_elimination(self.positions, self.advancing_count)
        if (
            isinstance(self.outcome, EliminationResult)
            and len(self.outcome.advancing) != self.advancing_count
        ):
            raise TabbitAdvancingCountError(self.advancing_count)

    def advancing_team_ids(self) -> list[int]:
        if isinstance(self.outcome, Ruling):
            return sorted(self.outcome.winning_team_ids)
        elif isinstance(self.outcome, EliminationResult):
            return [
                team_id
                for position, team_id in self.positions.team_ids.items()
                if position in self.outcome.advancing
            ]
        else:
            return []

    def decide(self, result: EliminationResult | Ruling) -> Self:
        """Decide the debate.

        Raises:
            TabbitTeamNotInDebateError: If a team that a ruling names is not in the
                debate.
            TabbitAdvancingCountError: If another number of teams should advance.
        """
        return replace(self, outcome=result)


type Debate = PreliminaryDebate | EliminationDebate
