"""Ranking the teams of an Australs tournament."""

import collections
from collections.abc import Collection
from collections.abc import Mapping
from fractions import Fraction

from tabbit.debating.formats.australs._debates import PreliminaryDebate
from tabbit.debating.formats.australs._regulations import TeamRanking
from tabbit.debating.formats.australs._results import JudgedTeamResult
from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import TeamRecord
from tabbit.debating.standings import TeamStanding
from tabbit.debating.standings import rank_by_measures


def rank_teams(
    team_ids: Collection[int],
    debates: Collection[PreliminaryDebate],
    ranking: TeamRanking,
    contending: Collection[int],
) -> list[TeamStanding]:
    """Rank teams from best to worst, with teams that are level sharing a rank.

    `contending` has the teams that a tie can be broken between by who won when they
    met.
    """
    debate_counts = dict.fromkeys(team_ids, 0)
    wins = dict.fromkeys(team_ids, 0)
    speaker_points = dict.fromkeys(team_ids, Fraction())
    opponent_ids: dict[int, list[int]] = {team_id: [] for team_id in team_ids}
    beaten_ids: dict[int, list[int]] = {team_id: [] for team_id in team_ids}
    for debate in debates:
        for team_id, result in debate.team_results().items():
            opponents = debate.positions.opponent_ids(team_id)
            debate_counts[team_id] += 1
            wins[team_id] += result.has_won
            if isinstance(result, JudgedTeamResult):
                speaker_points[team_id] += result.score
            opponent_ids[team_id] += opponents
            if result.has_won:
                beaten_ids[team_id] += opponents

    scores = {
        team_id: ranking.score(wins[team_id], debate_counts[team_id])
        for team_id in team_ids
    }
    before_head_to_head = {
        team_id: (scores[team_id], speaker_points[team_id]) for team_id in contending
    }
    head_to_head = _count_head_to_head(before_head_to_head, beaten_ids)
    records = {
        team_id: TeamRecord(
            debate_count=debate_counts[team_id],
            points=wins[team_id],
            measures=frozendict(
                {
                    ranking.measure: scores[team_id],
                    TeamMeasure.SPEAKER_POINTS: speaker_points[team_id],
                    TeamMeasure.HEAD_TO_HEAD: head_to_head.get(team_id, 0),
                    TeamMeasure.OPPONENTS_SPEAKER_POINTS: sum(
                        (
                            speaker_points[opponent]
                            for opponent in opponent_ids[team_id]
                        ),
                        Fraction(),
                    ),
                    TeamMeasure.OPPONENTS_WINS: sum(
                        wins[opponent] for opponent in opponent_ids[team_id]
                    ),
                }
            ),
        )
        for team_id in team_ids
    }
    return rank_by_measures(records)


def _count_head_to_head(
    scores: Mapping[int, tuple[Fraction, Fraction]],
    beaten_ids: Mapping[int, Collection[int]],
) -> dict[int, int]:
    """Count the wins of a team over the only other one that it is level with.

    Three teams that are level may not all have met, so theirs are not counted.
    """
    level = collections.defaultdict(list)
    for team_id, score in scores.items():
        level[score].append(team_id)

    head_to_head = dict.fromkeys(scores, 0)
    for team_ids in level.values():
        match team_ids:
            case [one, other]:
                head_to_head[one] = [*beaten_ids[one]].count(other)
                head_to_head[other] = [*beaten_ids[other]].count(one)
            case _:
                continue
    return head_to_head
