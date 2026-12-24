"""The rules of British Parliamentary debating."""

import collections
import enum
from collections.abc import Callable
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.power_pairing.history import History
from tabbit.debating.power_pairing.pull_ups import PullUpChoices
from tabbit.debating.power_pairing.seatings import Seatings
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError
from tabbit.exceptions import TabbitError


@final
class TabbitDebateError(TabbitError):
    pass


class TabbitBallotError(TabbitError, ValueError):
    pass


@final
class TabbitTiedTeamsError(TabbitBallotError):
    """Each tie has the positions of the teams that are level with each other."""

    def __init__(self, ties: Sequence[Sequence[DebatePosition]]) -> None:
        super().__init__("Two teams cannot have the same total points.")
        self.ties = ties


@final
class TabbitRoundUnfinishedError(TabbitError):
    pass


@final
class DebatePosition(enum.Enum):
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
            raise TabbitBallotError("Points must be a whole number from 50 to 100.")


@final
@dataclass(frozen=True, slots=True)
class Result:
    """How a team did in one debate."""

    team_points: int
    speaker_points: int

    @property
    def rank(self) -> int:
        return len(DebatePosition) - self.team_points


@final
@dataclass(frozen=True, slots=True)
class Ballot:
    """What the judges decided, with each team's speeches in speaking order."""

    speeches: frozendict[DebatePosition, tuple[Speech, Speech]]

    def __post_init__(self) -> None:
        if self.speeches.keys() != set(DebatePosition):
            raise TabbitBallotError("A ballot must have speeches from all four teams.")

        level: dict[int, list[DebatePosition]] = {}
        for position, points in self._speaker_points().items():
            level.setdefault(points, []).append(position)
        ties = [tied for tied in level.values() if len(tied) > 1]
        if len(ties) > 0:
            raise TabbitTiedTeamsError(ties)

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


@dataclass(frozen=True, slots=True, kw_only=True)
class _DrawnDebate:
    """The team in each position of a debate."""

    team_ids: frozendict[DebatePosition, int]
    pulled_up: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        if self.team_ids.keys() != set(DebatePosition):
            raise TabbitDebateError("A debate must have a team in every position.")

        if len(set(self.team_ids.values())) != len(self.team_ids):
            raise TabbitDebateError("A team cannot have two positions in a debate.")

        if not self.pulled_up <= set(self.team_ids.values()):
            raise TabbitDebateError("Only a team in the debate can be pulled up.")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class UndecidedDebate(_DrawnDebate):
    """A debate that has no ballot yet."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DecidedDebate(_DrawnDebate):
    ballot: Ballot

    def results(self) -> dict[int, Result]:
        results = self.ballot.results()
        return {
            team_id: results[position] for position, team_id in self.team_ids.items()
        }


type Debate = UndecidedDebate | DecidedDebate


type TeamHistory = History[DebatePosition]


def team_histories(
    team_ids: Collection[int],
    rounds: Collection[Collection[Debate]],
) -> dict[int, TeamHistory]:
    """Work out each team's history from the rounds before the one being drawn.

    Raises:
        TabbitRoundUnfinishedError: If a round has no debates, or one of its
            debates has not been decided.
    """
    if any(len(debates) == 0 for debates in rounds):
        raise TabbitRoundUnfinishedError

    finished = []
    for debate in (*debates for debates in rounds):
        match debate:
            case DecidedDebate():
                finished.append(debate)
            case UndecidedDebate():
                raise TabbitRoundUnfinishedError
            case _:  # pragma: no cover
                assert_never(debate)

    team_points = dict.fromkeys(team_ids, 0)
    pull_ups = dict.fromkeys(team_ids, 0)
    positions = {team_id: collections.Counter[DebatePosition]() for team_id in team_ids}
    for decided in finished:
        for team_id, result in decided.results().items():
            team_points[team_id] += result.team_points
        for team_id in decided.pulled_up:
            pull_ups[team_id] += 1
        for position, team_id in decided.team_ids.items():
            positions[team_id][position] += 1

    return {
        team_id: History(
            team_points=team_points[team_id],
            pull_ups=pull_ups[team_id],
            positions=frozendict(positions[team_id]),
        )
        for team_id in team_ids
    }


@final
@dataclass(frozen=True, slots=True)
class Turnout:
    """How many teams there are to draw."""

    teams: int

    @property
    def full_debates(self) -> int:
        return self.teams // len(DebatePosition)

    @property
    def spare_teams(self) -> int:
        return self.teams % len(DebatePosition)

    @property
    def missing_teams(self) -> int:
        """How many more teams would give the spare ones a full debate."""
        return -self.teams % len(DebatePosition)

    @property
    def can_be_drawn(self) -> bool:
        return self.full_debates > 0 and self.spare_teams == 0


def draw(
    histories: Mapping[int, TeamHistory],
    randbelow: Callable[[int], int],
) -> list[UndecidedDebate]:
    """Draw a round by section 36 of the WUDC constitution.

    The rules are set out in `docs/reference/draws.md`. `randbelow` makes each
    choice: given the number of ways that it can be made, it returns a whole number
    below that, each with the same chance.

    The debates are listed by the lowest team ID in each, so that their order says
    nothing about which bracket a debate is in.

    Raises:
        TabbitTeamCountError: If there are no teams, or some debates would be short
            of teams.
    """
    if not Turnout(len(histories)).can_be_drawn:
        raise TabbitTeamCountError(len(histories), len(DebatePosition))

    def lowest_team_id(debate: UndecidedDebate) -> int:
        return min(debate.team_ids.values())

    choices = PullUpChoices.most_even(DebatePosition, histories)
    debates = []
    for bracket in choices.nth(randbelow(choices.count)):
        seatings = Seatings.of(DebatePosition, bracket.allowed)
        for team_ids in seatings.nth(randbelow(seatings.count)):
            pulled_up = frozenset(
                team_id
                for team_id in team_ids.values()
                if histories[team_id].team_points < bracket.points
            )
            debates.append(UndecidedDebate(team_ids=team_ids, pulled_up=pulled_up))
    return sorted(debates, key=lowest_team_id)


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
        ranks = [result.rank for result in results]
        return cls(
            team_points=sum(result.team_points for result in results),
            speaker_points=sum(result.speaker_points for result in results),
            firsts=ranks.count(1),
            seconds=ranks.count(2),
        )


@final
@dataclass(frozen=True, slots=True, order=True)
class Standing:
    rank: int
    team_id: int
    score: Score


def rank_teams(
    team_ids: Collection[int],
    debates: Collection[DecidedDebate],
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


def debates_by_importance[Id](
    team_ids: Mapping[Id, Collection[int]],
    standings: Collection[Standing],
) -> list[list[Id]]:
    """Group debates that are as important as each other, from the most important.

    A debate is more important the more team points its teams have between them.
    Those that are as important stay in the order given.
    """
    points = {standing.team_id: standing.score.team_points for standing in standings}
    totals = {
        debate_id: sum(points[team_id] for team_id in of_debate)
        for debate_id, of_debate in team_ids.items()
    }
    from_most = sorted(set(totals.values()), reverse=True)
    return [
        [debate_id for debate_id, total in totals.items() if total == most]
        for most in from_most
    ]
