"""Debates between four teams, by the rules of the World Universities Championship."""

from tabbit.debating.formats.british_parliamentary._debates import Debate
from tabbit.debating.formats.british_parliamentary._debates import EliminationDebate
from tabbit.debating.formats.british_parliamentary._debates import EliminationResult
from tabbit.debating.formats.british_parliamentary._debates import Position
from tabbit.debating.formats.british_parliamentary._debates import PreliminaryDebate
from tabbit.debating.formats.british_parliamentary._debates import PreliminaryResult
from tabbit.debating.formats.british_parliamentary._debates import Result
from tabbit.debating.formats.british_parliamentary._debates import Speech
from tabbit.debating.formats.british_parliamentary._debates import TabbitNobodyWinsError
from tabbit.debating.formats.british_parliamentary._debates import (
    TabbitRankingNotInPointsError,
)
from tabbit.debating.formats.british_parliamentary._debates import TabbitTiedTeamsError
from tabbit.debating.formats.british_parliamentary._debates import TeamResult
from tabbit.debating.formats.british_parliamentary._draw import TeamHistory
from tabbit.debating.formats.british_parliamentary._draw import draw
from tabbit.debating.formats.british_parliamentary._draw import team_histories
from tabbit.debating.formats.british_parliamentary._regulations import Regulations
from tabbit.debating.formats.british_parliamentary._rules import rules
from tabbit.debating.formats.british_parliamentary._standings import rank_teams
from tabbit.debating.formats.british_parliamentary._tab import Tab

__all__ = [
    "Debate",
    "EliminationDebate",
    "EliminationResult",
    "Position",
    "PreliminaryDebate",
    "PreliminaryResult",
    "Regulations",
    "Result",
    "Speech",
    "Tab",
    "TabbitNobodyWinsError",
    "TabbitRankingNotInPointsError",
    "TabbitTiedTeamsError",
    "TeamHistory",
    "TeamResult",
    "draw",
    "rank_teams",
    "rules",
    "team_histories",
]
