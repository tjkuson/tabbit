"""The rules of British Parliamentary debating."""

import enum
import itertools
import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from typing import final

from tabbit.exceptions import TabbitBallotError
from tabbit.exceptions import TabbitDebateError
from tabbit.exceptions import TabbitTeamCountError


@final
class DebatePosition(enum.StrEnum):
    OPENING_GOVERNMENT = "opening_government"
    OPENING_OPPOSITION = "opening_opposition"
    CLOSING_GOVERNMENT = "closing_government"
    CLOSING_OPPOSITION = "closing_opposition"


@final
@dataclass(frozen=True, slots=True)
class Speech:
    speaker_id: int
    points: int

    def __post_init__(self) -> None:
        if self.points not in range(50, 101):
            raise TabbitBallotError("Points must be a whole number from 50 to 100.")


@final
@dataclass(frozen=True, slots=True)
class Result:
    """How a team did in one debate."""

    team_points: int
    speaker_points: int


@final
@dataclass(frozen=True, slots=True)
class Ballot:
    """What the judges decided, with each team's speeches in speaking order."""

    speeches: frozendict[DebatePosition, tuple[Speech, Speech]]

    def __post_init__(self) -> None:
        if self.speeches.keys() != set(DebatePosition):
            raise TabbitBallotError("A ballot must have speeches from all four teams.")

        if len(set(self._speaker_points().values())) != len(self.speeches):
            raise TabbitBallotError("Two teams cannot have the same total points.")

    def _speaker_points(self) -> Mapping[DebatePosition, int]:
        return {
            position: first.points + second.points
            for position, (first, second) in self.speeches.items()
        }

    def results(self) -> Mapping[DebatePosition, Result]:
        """Give each team a point for every team that it beat."""
        speaker_points = self._speaker_points()
        return {
            position: Result(
                team_points=sum(points > other for other in speaker_points.values()),
                speaker_points=points,
            )
            for position, points in speaker_points.items()
        }


@final
@dataclass(frozen=True, slots=True)
class Debate:
    """The team in each position, with the ballot once there is one."""

    team_ids: frozendict[DebatePosition, int]
    ballot: Ballot | None = None

    def __post_init__(self) -> None:
        if self.team_ids.keys() != set(DebatePosition):
            raise TabbitDebateError("A debate must have a team in every position.")

        if len(set(self.team_ids.values())) != len(self.team_ids):
            raise TabbitDebateError("A team cannot have two positions in a debate.")

    def results(self) -> dict[int, Result]:
        """Get each team's result, or nothing if there is no ballot yet."""
        if self.ballot is None:
            return {}

        results = self.ballot.results()
        return {
            team_id: results[position] for position, team_id in self.team_ids.items()
        }


def draw_at_random(team_ids: Sequence[int]) -> list[Debate]:
    """Put every team into a debate, with random opponents and positions.

    Raises:
        TabbitTeamCountError: If there are no teams, or some debates would be short
            of teams.
    """
    if len(team_ids) == 0 or len(team_ids) % len(DebatePosition) != 0:
        raise TabbitTeamCountError(len(team_ids))

    shuffled = random.sample(team_ids, k=len(team_ids))
    return [
        Debate(team_ids=frozendict(zip(DebatePosition, debate, strict=True)))
        for debate in itertools.batched(shuffled, len(DebatePosition), strict=True)
    ]


@final
@dataclass(frozen=True, slots=True, order=True)
class Score:
    """A team's total results. The order of the fields decides how ties are broken."""

    team_points: int
    speaker_points: int
    firsts: int
    seconds: int

    @classmethod
    def from_results(cls, results: Collection[Result]) -> Self:
        team_points = [result.team_points for result in results]
        return cls(
            team_points=sum(team_points),
            speaker_points=sum(result.speaker_points for result in results),
            firsts=team_points.count(3),
            seconds=team_points.count(2),
        )


@final
@dataclass(frozen=True, slots=True, order=True)
class Standing:
    rank: int
    team_id: int
    score: Score


def rank_teams(
    team_ids: Collection[int],
    debates: Collection[Debate],
) -> list[Standing]:
    """Rank teams from best to worst, with teams that are level sharing a rank."""
    results: dict[int, list[Result]] = {team_id: [] for team_id in team_ids}
    for debate in debates:
        for team_id, result in debate.results().items():
            results[team_id].append(result)

    scores = {
        team_id: Score.from_results(team_results)
        for team_id, team_results in results.items()
    }
    best_first = sorted(scores.values(), reverse=True)
    return sorted(
        Standing(rank=best_first.index(score) + 1, team_id=team_id, score=score)
        for team_id, score in scores.items()
    )
