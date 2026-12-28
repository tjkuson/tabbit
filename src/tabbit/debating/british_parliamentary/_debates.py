import enum
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import replace
from typing import ClassVar
from typing import final

from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitAdvancingCountError
from tabbit.debating.results import TabbitResultError
from tabbit.debating.results import TabbitResultKindError
from tabbit.debating.results import Undecided


@final
class TabbitTiedTeamsError(TabbitResultError):
    """Each tie has the positions of the teams that are level with each other."""

    def __init__(self, ties: Sequence[Sequence[Position]]) -> None:
        super().__init__("Two teams cannot have the same total points.")
        self.ties = ties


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

    speeches: frozendict[Position, tuple[Speech, Speech]]

    def __post_init__(self) -> None:
        if self.speeches.keys() != set(Position):
            raise TabbitResultError("A result must have speeches from all four teams.")

        level: dict[int, list[Position]] = {}
        for position, points in self._speaker_points().items():
            level.setdefault(points, []).append(position)
        ties = [tied for tied in level.values() if len(tied) > 1]
        if len(ties) > 0:
            raise TabbitTiedTeamsError(ties)

    def _speaker_points(self) -> Mapping[Position, int]:
        return {
            position: first.points + second.points
            for position, (first, second) in self.speeches.items()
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

    def best_points(self) -> dict[int, int]:
        """Give each speaker the points of their best speech.

        A speaker may give both of their team's speeches.
        """
        speeches = [speech for pair in self.speeches.values() for speech in pair]
        best: dict[int, int] = {}
        for speech in speeches:
            so_far = best.get(speech.speaker_id, speech.points)
            best[speech.speaker_id] = max(so_far, speech.points)
        return best


@final
@dataclass(frozen=True, slots=True)
class EliminationResult:
    advancing: frozenset[Position]


type Result = PreliminaryResult | EliminationResult


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreliminaryDebate:
    positions: TeamPositions[Position]
    outcome: PreliminaryResult | Undecided = Undecided

    def team_results(self) -> dict[int, TeamResult]:
        if self.outcome is Undecided:
            return {}
        return self.positions.by_team(self.outcome.team_results())


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EliminationDebate:
    positions: TeamPositions[Position]
    advancing_count: int
    outcome: EliminationResult | Undecided = Undecided

    def __post_init__(self) -> None:
        if self.outcome is Undecided:
            return
        if len(self.outcome.advancing) != self.advancing_count:
            raise TabbitAdvancingCountError(self.advancing_count)

    def advancing_team_ids(self) -> list[int]:
        if self.outcome is Undecided:
            return []
        return [
            team_id
            for position, team_id in self.positions.team_ids.items()
            if position in self.outcome.advancing
        ]


type Debate = PreliminaryDebate | EliminationDebate


def decide(debate: Debate, result: object) -> Debate:
    """Decide a debate by a result, which can be from any format.

    Raises:
        TabbitResultKindError: If it is not of the kind that the debate takes.
        TabbitAdvancingCountError: If another number of teams should advance.
    """
    match debate, result:
        case PreliminaryDebate(), PreliminaryResult():
            return replace(debate, outcome=result)
        case EliminationDebate(), EliminationResult():
            return replace(debate, outcome=result)
        case _:
            raise TabbitResultKindError
