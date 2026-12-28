"""Ranking teams, by rule 7.1 of the Debate Rules of August 2026."""

import collections
import math
from collections.abc import Collection
from fractions import Fraction
from statistics import mean
from typing import assert_never

from tabbit.debating.formats.wsdc._debates import PreliminaryDebate
from tabbit.debating.formats.wsdc._regulations import BallotCount
from tabbit.debating.formats.wsdc._results import JudgedTeamResult
from tabbit.debating.formats.wsdc._results import PanelDecision
from tabbit.debating.formats.wsdc._results import UnopposedTeamResult
from tabbit.debating.formats.wsdc._results import WalkoverTeamResult
from tabbit.debating.results import Undecided
from tabbit.debating.rulings import RuledTeamResult
from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import TeamRecord
from tabbit.debating.standings import TeamStanding
from tabbit.debating.standings import rank_by_measures


def rank_teams(
    team_ids: Collection[int],
    debates: Collection[PreliminaryDebate],
    ballot_count: BallotCount,
) -> list[TeamStanding]:
    """Rank teams from best to worst, with teams that are level sharing a rank.

    A team's other debates decide one that it is unopposed in (rule 6.4(d)), so that
    counts once all of them are decided. A win or loss by a ruling is worth as many
    ballots as one by walkover.
    """
    settled: dict[int, list[JudgedTeamResult | WalkoverTeamResult]] = {
        team_id: [] for team_id in team_ids
    }
    unopposed = collections.Counter[int]()
    undecided_ids: set[int] = set()
    for debate in debates:
        if debate.outcome is Undecided:
            undecided_ids.update(debate.positions.team_ids.values())
        for team_id, result in debate.team_results().items():
            match result:
                case JudgedTeamResult() | WalkoverTeamResult():
                    settled[team_id].append(result)
                case RuledTeamResult(has_won=True):
                    settled[team_id].append(WalkoverTeamResult.won())
                case RuledTeamResult():
                    settled[team_id].append(WalkoverTeamResult.lost())
                case UnopposedTeamResult():
                    unopposed[team_id] += 1
                case _:  # pragma: no cover
                    assert_never(result)

    records = {}
    for team_id, of_team in settled.items():
        pending = unopposed[team_id] if team_id in undecided_ids else 0
        counted = unopposed[team_id] - pending
        records[team_id] = _record(of_team, counted, pending, ballot_count)
    return rank_by_measures(records)


def _record(
    settled: Collection[JudgedTeamResult | WalkoverTeamResult],
    unopposed: int,
    pending_forfeits: int,
    ballot_count: BallotCount,
) -> TeamRecord:
    """Work out how a team has done.

    The score is averaged over the debates that were held, so that a walkover is worth
    the team's own average. By rule 6.4(d), a team that is unopposed in a debate wins
    it if it wins most of its others, and has their average number of ballots.
    """
    scores = [
        result.score for result in settled if isinstance(result, JudgedTeamResult)
    ]
    ballots = [ballot_count.count(result) for result in settled]
    wins_opposed = sum(result.has_won for result in settled)
    wins_unopposed = unopposed if 2 * wins_opposed > len(settled) else 0
    wins = wins_opposed + wins_unopposed
    return TeamRecord(
        debate_count=len(settled) + unopposed,
        points=wins,
        measures=frozendict(
            {
                TeamMeasure.WINS: wins,
                TeamMeasure.BALLOTS: sum(
                    ballots,
                    unopposed * _ballots_unopposed(_mean(ballots)),
                ),
                TeamMeasure.AVERAGE_SCORE: _mean(scores),
            }
        ),
        pending_forfeits=pending_forfeits,
    )


def _mean(numbers: Collection[Fraction]) -> Fraction:
    return mean(numbers) if len(numbers) > 0 else Fraction()


def _ballots_unopposed(average: Fraction) -> Fraction:
    """Round a team's average ballots to a whole number up to 3, with halves down."""
    return Fraction(min(3, math.ceil(average - Fraction(1, 2))))


def list_teams_with_too_many_substitutes(
    debates: Collection[PreliminaryDebate],
) -> list[int]:
    """List the teams that rule 7.1(c) keeps from breaking.

    It lets a team have one substitute speech.
    """
    substitutes = collections.Counter[int]()
    for debate in debates:
        if isinstance(debate.outcome, PanelDecision):
            for side, team_id in debate.positions.team_ids.items():
                speakers = debate.outcome.speakers.of(side)
                substitutes[team_id] += speakers.substitute_speeches
    return [team_id for team_id, speeches in substitutes.items() if speeches > 1]
