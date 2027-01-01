from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import TeamRecord
from tabbit.debating.standings import rank_by_measures


def _record(wins: int, speaker_points: int) -> TeamRecord:
    return TeamRecord(
        debate_count=2,
        points=wins,
        measures=frozendict(
            {
                TeamMeasure.WINS: wins,
                TeamMeasure.SPEAKER_POINTS: speaker_points,
            }
        ),
    )


def test_a_measure_only_counts_if_teams_are_level_on_those_before_it() -> None:
    """Team 3 has the most points and the fewest wins."""
    records = {
        1: _record(wins=2, speaker_points=780),
        2: _record(wins=2, speaker_points=790),
        3: _record(wins=1, speaker_points=800),
    }

    standings = rank_by_measures(records)

    assert [standing.team_id for standing in standings] == [2, 1, 3]


def test_teams_that_are_level_share_a_rank() -> None:
    """If two teams share first place, the next team is third."""
    records = {
        1: _record(wins=2, speaker_points=780),
        2: _record(wins=1, speaker_points=780),
        3: _record(wins=2, speaker_points=780),
    }

    standings = rank_by_measures(records)

    assert [(standing.rank, standing.team_id) for standing in standings] == [
        (1, 1),
        (1, 3),
        (3, 2),
    ]
