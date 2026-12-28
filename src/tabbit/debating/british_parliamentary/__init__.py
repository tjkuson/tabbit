"""Debates between four teams, by the rules of the World Universities Championship."""

from tabbit.debating.british_parliamentary._debates import Debate
from tabbit.debating.british_parliamentary._debates import EliminationDebate
from tabbit.debating.british_parliamentary._debates import EliminationResult
from tabbit.debating.british_parliamentary._debates import Position
from tabbit.debating.british_parliamentary._debates import PreliminaryDebate
from tabbit.debating.british_parliamentary._debates import PreliminaryResult
from tabbit.debating.british_parliamentary._debates import Result
from tabbit.debating.british_parliamentary._debates import Speech
from tabbit.debating.british_parliamentary._debates import TabbitTiedTeamsError
from tabbit.debating.british_parliamentary._debates import TeamResult
from tabbit.debating.british_parliamentary._debates import decide
from tabbit.debating.british_parliamentary._draw import TeamHistory
from tabbit.debating.british_parliamentary._draw import draw
from tabbit.debating.british_parliamentary._draw import team_histories
from tabbit.debating.british_parliamentary._regulations import Regulations
from tabbit.debating.british_parliamentary._standings import SpeakerScore
from tabbit.debating.british_parliamentary._standings import SpeakerStanding
from tabbit.debating.british_parliamentary._standings import TeamScore
from tabbit.debating.british_parliamentary._standings import TeamStanding
from tabbit.debating.british_parliamentary._standings import rank_speakers
from tabbit.debating.british_parliamentary._standings import rank_teams

__all__ = [
    "Debate",
    "EliminationDebate",
    "EliminationResult",
    "Position",
    "PreliminaryDebate",
    "PreliminaryResult",
    "Regulations",
    "Result",
    "SpeakerScore",
    "SpeakerStanding",
    "Speech",
    "TabbitTiedTeamsError",
    "TeamHistory",
    "TeamResult",
    "TeamScore",
    "TeamStanding",
    "decide",
    "draw",
    "rank_speakers",
    "rank_teams",
    "team_histories",
]
