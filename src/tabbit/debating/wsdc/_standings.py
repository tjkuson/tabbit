"""Ranking teams and speakers, by rule 7.1 of the Debate Rules of August 2026."""

import collections
import math
from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from statistics import mean
from typing import Self
from typing import final

from tabbit.debating._ranking import rank_from_best
from tabbit.debating.results import Undecided
from tabbit.debating.wsdc._debates import PreliminaryDebate
from tabbit.debating.wsdc._regulations import BallotCount
from tabbit.debating.wsdc._results import JudgedTeamResult
from tabbit.debating.wsdc._results import PanelDecision
from tabbit.debating.wsdc._results import SettledTeamResult
from tabbit.debating.wsdc._results import SpeechKind
from tabbit.debating.wsdc._results import UnopposedTeamResult


@final
@dataclass(frozen=True, slots=True, order=True)
class TeamScore:
    """A team's record. The order of the fields is how ties are broken (rule 7.1).

    The score is averaged over the debates that were held, so that a walkover is worth
    the team's own average. By rule 6.4(d), a team that is unopposed in a debate wins
    it if it wins most of its others, and has their average number of ballots.
    """

    wins: int
    ballots: Fraction
    average_score: Fraction

    @property
    def bracket(self) -> int:
        return self.wins

    @classmethod
    def from_results(
        cls,
        settled: Collection[SettledTeamResult],
        unopposed: int,
        ballot_count: BallotCount,
    ) -> Self:
        scores = [
            result.score for result in settled if isinstance(result, JudgedTeamResult)
        ]
        ballots = [ballot_count.count(result) for result in settled]
        wins = sum(result.has_won for result in settled)
        wins_unopposed = unopposed if 2 * wins > len(settled) else 0
        return cls(
            wins=wins + wins_unopposed,
            ballots=sum(ballots, unopposed * _ballots_unopposed(_mean(ballots))),
            average_score=_mean(scores),
        )


def _mean(numbers: Collection[Fraction]) -> Fraction:
    return mean(numbers) if len(numbers) > 0 else Fraction()


def _ballots_unopposed(average: Fraction) -> Fraction:
    """Round a team's average ballots to a whole number up to 3, with halves down."""
    return Fraction(min(3, math.ceil(average - Fraction(1, 2))))


@final
@dataclass(frozen=True, slots=True)
class TeamStanding:
    """A team's place among the others.

    `pending_forfeits` counts the debates that it is unopposed in and that are not in
    its score yet.
    """

    rank: int
    team_id: int
    score: TeamScore
    pending_forfeits: int
    substitute_speeches: int

    @property
    def has_too_many_substitutes(self) -> bool:
        """Say whether rule 7.1(c) keeps the team from breaking. It allows one."""
        return self.substitute_speeches > 1


def rank_teams(
    team_ids: Collection[int],
    debates: Collection[PreliminaryDebate],
    ballot_count: BallotCount,
) -> list[TeamStanding]:
    """Rank teams from best to worst, with teams that are level sharing a rank.

    A team's other debates decide one that it is unopposed in (rule 6.4(d)), so that
    counts once all of them are decided.
    """
    settled: dict[int, list[SettledTeamResult]] = {team_id: [] for team_id in team_ids}
    unopposed = collections.Counter[int]()
    undecided_ids: set[int] = set()
    for debate in debates:
        if debate.outcome is Undecided:
            undecided_ids.update(debate.positions.team_ids.values())
        for team_id, result in debate.team_results().items():
            if isinstance(result, UnopposedTeamResult):
                unopposed[team_id] += 1
            else:
                settled[team_id].append(result)

    pending = {
        team_id: unopposed[team_id] if team_id in undecided_ids else 0
        for team_id in team_ids
    }
    scores = {
        team_id: TeamScore.from_results(
            of_team,
            unopposed[team_id] - pending[team_id],
            ballot_count,
        )
        for team_id, of_team in settled.items()
    }
    substitutes = _count_substitute_speeches(debates)
    return [
        TeamStanding(
            rank=rank,
            team_id=team_id,
            score=scores[team_id],
            pending_forfeits=pending[team_id],
            substitute_speeches=substitutes[team_id],
        )
        for rank, team_id in rank_from_best(scores)
    ]


def _count_substitute_speeches(
    debates: Collection[PreliminaryDebate],
) -> collections.Counter[int]:
    substitutes = collections.Counter[int]()
    for debate in debates:
        if isinstance(debate.outcome, PanelDecision):
            for side, team_id in debate.positions.team_ids.items():
                speakers = debate.outcome.speakers.of(side)
                substitutes[team_id] += speakers.substitute_speeches
    return substitutes


@final
@dataclass(frozen=True, slots=True)
class SpeakerScore[Id]:
    """What the judges gave a speaker's counted speech in each debate, on average."""

    score_by_debate: frozendict[Id, Fraction]

    @property
    def average(self) -> Fraction:
        return mean(self.score_by_debate.values())


@final
@dataclass(frozen=True, slots=True)
class SpeakerStanding[Id]:
    rank: int
    speaker_id: int
    score: SpeakerScore[Id]


def rank_speakers[Id](
    speaker_ids: Collection[int],
    debates: Mapping[Id, PreliminaryDebate],
    kind: SpeechKind,
) -> list[SpeakerStanding[Id]]:
    """Rank speakers by their average for a kind of speech, from the best.

    Speakers that are level share a rank. One with no speech that counts has no
    average, and is left out. Each score keeps the debates in the order given.
    """
    by_speaker: dict[int, dict[Id, Fraction]] = {}
    for debate_id, debate in debates.items():
        if not isinstance(debate.outcome, PanelDecision):
            continue
        for speaker_id, score in debate.outcome.counted_scores(kind).items():
            if speaker_id in speaker_ids:
                by_speaker.setdefault(speaker_id, {})[debate_id] = score

    speaker_scores = {
        speaker_id: SpeakerScore(frozendict(by_debate))
        for speaker_id, by_debate in by_speaker.items()
    }
    averages = {
        speaker_id: score.average for speaker_id, score in speaker_scores.items()
    }
    return [
        SpeakerStanding(
            rank=rank,
            speaker_id=speaker_id,
            score=speaker_scores[speaker_id],
        )
        for rank, speaker_id in rank_from_best(averages)
    ]
