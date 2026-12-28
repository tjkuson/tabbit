"""Ranking the teams and speakers of a British Parliamentary tournament."""

from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self
from typing import final

from tabbit.debating._ranking import rank_from_best
from tabbit.debating.british_parliamentary._debates import PreliminaryDebate
from tabbit.debating.british_parliamentary._debates import TeamResult
from tabbit.debating.results import Undecided


@final
@dataclass(frozen=True, slots=True, order=True)
class TeamScore:
    """A team's total results. The order of the fields decides how ties are broken."""

    team_points: int
    speaker_points: int
    firsts: int
    seconds: int
    draw_strength: int

    @property
    def bracket(self) -> int:
        return self.team_points

    @classmethod
    def from_results(
        cls, results: Collection[TeamResult], *, draw_strength: int
    ) -> Self:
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
    debates: Collection[PreliminaryDebate],
) -> list[TeamStanding]:
    """Rank teams from best to worst, with teams that are level sharing a rank."""
    results: dict[int, list[TeamResult]] = {team_id: [] for team_id in team_ids}
    for debate in debates:
        for team_id, result in debate.team_results().items():
            results[team_id].append(result)

    team_points = {
        team_id: sum(result.team_points for result in team_results)
        for team_id, team_results in results.items()
    }
    draw_strength = dict.fromkeys(team_ids, 0)
    for debate in debates:
        opponents = debate.team_results().keys()
        in_debate = sum(team_points[team_id] for team_id in opponents)
        for team_id in opponents:
            draw_strength[team_id] += in_debate - team_points[team_id]

    scores = {
        team_id: TeamScore.from_results(
            team_results,
            draw_strength=draw_strength[team_id],
        )
        for team_id, team_results in results.items()
    }
    return [
        TeamStanding(rank=rank, team_id=team_id, score=scores[team_id])
        for rank, team_id in rank_from_best(scores)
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
    debates: Mapping[Id, PreliminaryDebate],
) -> list[SpeakerStanding[Id]]:
    """Rank speakers by their total points, with speakers that are level sharing a rank.

    Only a speaker's best speech in a debate counts, and each score keeps the debates
    in the order given. The speeches of speakers who are not being ranked are ignored.
    """
    by_speaker: dict[int, dict[Id, int]] = {
        speaker_id: {} for speaker_id in speaker_ids
    }
    for debate_id, debate in debates.items():
        if debate.outcome is Undecided:
            continue
        for speaker_id, points in debate.outcome.best_points().items():
            if speaker_id in by_speaker:
                by_speaker[speaker_id][debate_id] = points

    scores = {
        speaker_id: SpeakerScore(frozendict(by_debate))
        for speaker_id, by_debate in by_speaker.items()
    }
    totals = {speaker_id: score.total for speaker_id, score in scores.items()}
    return [
        SpeakerStanding(rank=rank, speaker_id=speaker_id, score=scores[speaker_id])
        for rank, speaker_id in rank_from_best(totals)
    ]
