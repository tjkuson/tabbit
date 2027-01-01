"""Ranking the teams of a British Parliamentary tournament."""

from collections.abc import Collection

from tabbit.debating.formats.british_parliamentary._debates import PreliminaryDebate
from tabbit.debating.formats.british_parliamentary._debates import TeamResult
from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import TeamRecord
from tabbit.debating.standings import TeamStanding
from tabbit.debating.standings import rank_by_measures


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
        team_id: sum(result.team_points for result in of_team)
        for team_id, of_team in results.items()
    }
    draw_strength = dict.fromkeys(team_ids, 0)
    for debate in debates:
        for team_id in debate.team_results():
            draw_strength[team_id] += sum(
                team_points[opponent_id]
                for opponent_id in debate.positions.opponent_ids(team_id)
            )

    records = {}
    for team_id, of_team in results.items():
        places = [result.rank for result in of_team]
        records[team_id] = TeamRecord(
            debate_count=len(of_team),
            points=team_points[team_id],
            measures=frozendict(
                {
                    TeamMeasure.TEAM_POINTS: team_points[team_id],
                    TeamMeasure.SPEAKER_POINTS: sum(
                        result.speaker_points for result in of_team
                    ),
                    TeamMeasure.FIRSTS: places.count(1),
                    TeamMeasure.SECONDS: places.count(2),
                    TeamMeasure.DRAW_STRENGTH: draw_strength[team_id],
                }
            ),
        )
    return rank_by_measures(records)
