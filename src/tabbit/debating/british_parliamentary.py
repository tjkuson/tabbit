import collections
import enum
import random
from collections.abc import Callable
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.elimination import BreakSize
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
class TabbitBallotKindError(TabbitBallotError):
    def __init__(self) -> None:
        super().__init__("The ballot is not of the kind that the debate takes.")


@final
class TabbitAdvancingCountError(TabbitBallotError):
    def __init__(self, advancing_count: int) -> None:
        super().__init__(f"The debate has {advancing_count} advancing teams.")
        self.advancing_count = advancing_count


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
class PreliminaryBallot:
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
class EliminationBallot:
    advancing: frozenset[DebatePosition]


type Ballot = PreliminaryBallot | EliminationBallot


@final
@dataclass(frozen=True, slots=True)
class Seating:
    """The team in each position of a debate."""

    team_ids: frozendict[DebatePosition, int]

    def __post_init__(self) -> None:
        if self.team_ids.keys() != set(DebatePosition):
            raise TabbitDebateError("A debate must have a team in every position.")

        if len(set(self.team_ids.values())) != len(self.team_ids):
            raise TabbitDebateError("A team cannot have two positions in a debate.")

    def position_of(self, team_id: int) -> DebatePosition:
        positions = {team: position for position, team in self.team_ids.items()}
        return positions[team_id]

    @classmethod
    def by_lot(cls, team_ids: Sequence[int], rng: random.Random) -> Self:
        """Seat the teams by lot, following section 38.1 of the WUDC constitution."""
        by_lot = rng.sample(team_ids, len(team_ids))
        return cls(frozendict(zip(DebatePosition, by_lot, strict=True)))


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class UndecidedPreliminaryDebate:
    seating: Seating
    pulled_up: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        _check_pulled_up(self.seating, self.pulled_up)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DecidedPreliminaryDebate:
    seating: Seating
    pulled_up: frozenset[int] = frozenset()
    ballot: PreliminaryBallot

    def __post_init__(self) -> None:
        _check_pulled_up(self.seating, self.pulled_up)

    def results(self) -> dict[int, Result]:
        results = self.ballot.results()
        return {
            team_id: results[position]
            for position, team_id in self.seating.team_ids.items()
        }


def _check_pulled_up(seating: Seating, pulled_up: frozenset[int]) -> None:
    if not pulled_up <= set(seating.team_ids.values()):
        raise TabbitDebateError("Only a team in the debate can be pulled up.")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class UndecidedEliminationDebate:
    seating: Seating
    advancing_count: int


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DecidedEliminationDebate:
    seating: Seating
    advancing_count: int
    ballot: EliminationBallot

    def __post_init__(self) -> None:
        if len(self.ballot.advancing) != self.advancing_count:
            raise TabbitAdvancingCountError(self.advancing_count)

    def advancing_team_ids(self) -> list[int]:
        return [
            team_id
            for position, team_id in self.seating.team_ids.items()
            if position in self.ballot.advancing
        ]


type PreliminaryDebate = UndecidedPreliminaryDebate | DecidedPreliminaryDebate

type EliminationDebate = UndecidedEliminationDebate | DecidedEliminationDebate

type Debate = PreliminaryDebate | EliminationDebate

type DecidedDebate = DecidedPreliminaryDebate | DecidedEliminationDebate


def decide(debate: Debate, ballot: Ballot) -> DecidedDebate:
    match debate, ballot:
        case (
            UndecidedPreliminaryDebate() | DecidedPreliminaryDebate(),
            PreliminaryBallot(),
        ):
            return DecidedPreliminaryDebate(
                seating=debate.seating,
                pulled_up=debate.pulled_up,
                ballot=ballot,
            )
        case (
            UndecidedEliminationDebate() | DecidedEliminationDebate(),
            EliminationBallot(),
        ):
            return DecidedEliminationDebate(
                seating=debate.seating,
                advancing_count=debate.advancing_count,
                ballot=ballot,
            )
        case _:
            raise TabbitBallotKindError


type TeamHistory = History[DebatePosition]


def team_histories(
    team_ids: Collection[int],
    rounds: Collection[Collection[PreliminaryDebate]],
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
            case DecidedPreliminaryDebate():
                finished.append(debate)
            case UndecidedPreliminaryDebate():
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
        for position, team_id in decided.seating.team_ids.items():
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
) -> list[UndecidedPreliminaryDebate]:
    """Draw a round by section 36 of the WUDC constitution.

    The rules are set out in `docs/reference/draws.md`. `randbelow` makes each
    choice. Given the number of ways to make it, `randbelow` returns a whole number
    below that, each with the same chance.

    The debates are listed by the lowest team ID in each, so that their order says
    nothing about which bracket a debate is in.

    Raises:
        TabbitTeamCountError: If there are no teams, or some debates would be short
            of teams.
    """
    if not Turnout(len(histories)).can_be_drawn:
        raise TabbitTeamCountError(len(histories), len(DebatePosition))

    def lowest_team_id(debate: UndecidedPreliminaryDebate) -> int:
        return min(debate.seating.team_ids.values())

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
            seating = Seating(team_ids)
            debates.append(
                UndecidedPreliminaryDebate(seating=seating, pulled_up=pulled_up)
            )
    return sorted(debates, key=lowest_team_id)


def break_size(team_count: int) -> BreakSize:
    return BreakSize(team_count, teams_per_debate=len(DebatePosition))


@final
@dataclass(frozen=True, slots=True, order=True)
class TeamScore:
    """A team's total results. The order of the fields decides how ties are broken."""

    team_points: int
    speaker_points: int
    firsts: int
    seconds: int
    draw_strength: int

    @classmethod
    def from_results(cls, results: Collection[Result], *, draw_strength: int) -> Self:
        ranks = [result.rank for result in results]
        return cls(
            team_points=sum(result.team_points for result in results),
            speaker_points=sum(result.speaker_points for result in results),
            firsts=ranks.count(1),
            seconds=ranks.count(2),
            draw_strength=draw_strength,
        )


@final
@dataclass(frozen=True, slots=True)
class TeamStanding:
    rank: int
    team_id: int
    score: TeamScore


def rank_teams(
    team_ids: Collection[int],
    debates: Collection[DecidedPreliminaryDebate],
) -> list[TeamStanding]:
    """Rank teams from best to worst, with teams that are level sharing a rank."""
    results: dict[int, list[Result]] = {team_id: [] for team_id in team_ids}
    for debate in debates:
        for team_id, result in debate.results().items():
            results[team_id].append(result)

    team_points = {
        team_id: sum(result.team_points for result in team_results)
        for team_id, team_results in results.items()
    }
    draw_strength = dict.fromkeys(team_ids, 0)
    for debate in debates:
        debate_team_ids = debate.seating.team_ids.values()
        in_debate = sum(team_points[team_id] for team_id in debate_team_ids)
        for team_id in debate_team_ids:
            draw_strength[team_id] += in_debate - team_points[team_id]

    scores = {
        team_id: TeamScore.from_results(
            team_results,
            draw_strength=draw_strength[team_id],
        )
        for team_id, team_results in results.items()
    }
    best_first = sorted(scores.values(), reverse=True)
    ranked = sorted(
        (best_first.index(score) + 1, team_id) for team_id, score in scores.items()
    )
    return [
        TeamStanding(rank=rank, team_id=team_id, score=scores[team_id])
        for rank, team_id in ranked
    ]


@final
@dataclass(frozen=True, slots=True)
class SpeakerScore[Id]:
    """The points of a speaker's best speech in each debate."""

    points_by_debate: frozendict[Id, int]

    @property
    def total(self) -> int:
        return sum(self.points_by_debate.values())


@final
@dataclass(frozen=True, slots=True)
class SpeakerStanding[Id]:
    rank: int
    speaker_id: int
    score: SpeakerScore[Id]


def rank_speakers[Id](
    speaker_ids: Collection[int],
    debates: Mapping[Id, DecidedPreliminaryDebate],
) -> list[SpeakerStanding[Id]]:
    """Rank speakers by their total points, with speakers that are level sharing a rank.

    Only a speaker's best speech in a debate counts, and each score keeps the debates
    in the order given. The speeches of speakers who are not being ranked are ignored.
    """
    by_speaker: dict[int, dict[Id, int]] = {
        speaker_id: {} for speaker_id in speaker_ids
    }
    for debate_id, debate in debates.items():
        for speaker_id, points in debate.ballot.best_points().items():
            if speaker_id in by_speaker:
                by_speaker[speaker_id][debate_id] = points

    scores = {
        speaker_id: SpeakerScore(frozendict(by_debate))
        for speaker_id, by_debate in by_speaker.items()
    }
    best_first = sorted((score.total for score in scores.values()), reverse=True)
    ranked = sorted(
        (best_first.index(score.total) + 1, speaker_id)
        for speaker_id, score in scores.items()
    )
    return [
        SpeakerStanding(rank=rank, speaker_id=speaker_id, score=scores[speaker_id])
        for rank, speaker_id in ranked
    ]


def debates_by_importance[Id](
    team_ids: Mapping[Id, Collection[int]],
    standings: Collection[TeamStanding],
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
