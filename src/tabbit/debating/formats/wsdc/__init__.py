"""Debates by the rules of the World Schools Debating Championships."""

from tabbit.debating.formats.wsdc._debates import Debate
from tabbit.debating.formats.wsdc._debates import EliminationDebate
from tabbit.debating.formats.wsdc._debates import EliminationDebateBeforeToss
from tabbit.debating.formats.wsdc._debates import PreliminaryDebate
from tabbit.debating.formats.wsdc._debates import TabbitNoWinnerError
from tabbit.debating.formats.wsdc._draw import draw
from tabbit.debating.formats.wsdc._draw_in_advance import TabbitTooManyRoundsError
from tabbit.debating.formats.wsdc._draw_in_advance import check_draw_in_advance
from tabbit.debating.formats.wsdc._draw_in_advance import draw_every_round
from tabbit.debating.formats.wsdc._marks import ReplyMarks
from tabbit.debating.formats.wsdc._marks import SubstantiveMarks
from tabbit.debating.formats.wsdc._marks import TabbitSpeechTotalError
from tabbit.debating.formats.wsdc._marks import TeamMarks
from tabbit.debating.formats.wsdc._regulations import BallotCount
from tabbit.debating.formats.wsdc._regulations import DrawMethod
from tabbit.debating.formats.wsdc._regulations import Regulations
from tabbit.debating.formats.wsdc._results import Forfeit
from tabbit.debating.formats.wsdc._results import JudgedTeamResult
from tabbit.debating.formats.wsdc._results import PanelDecision
from tabbit.debating.formats.wsdc._results import Result
from tabbit.debating.formats.wsdc._results import SettledTeamResult
from tabbit.debating.formats.wsdc._results import TabbitRepeatedSpeakerError
from tabbit.debating.formats.wsdc._results import TabbitSpeakerNotAnnouncedError
from tabbit.debating.formats.wsdc._results import TeamResult
from tabbit.debating.formats.wsdc._results import TeamSpeakers
from tabbit.debating.formats.wsdc._results import UnopposedTeamResult
from tabbit.debating.formats.wsdc._results import Walkover
from tabbit.debating.formats.wsdc._results import WalkoverTeamResult
from tabbit.debating.formats.wsdc._rules import rules
from tabbit.debating.formats.wsdc._sides import Side
from tabbit.debating.formats.wsdc._standings import rank_teams
from tabbit.debating.formats.wsdc._tab import Tab
from tabbit.debating.formats.wsdc._tab import TooManySubstitutes

__all__ = [
    "BallotCount",
    "Debate",
    "DrawMethod",
    "EliminationDebate",
    "EliminationDebateBeforeToss",
    "Forfeit",
    "JudgedTeamResult",
    "PanelDecision",
    "PreliminaryDebate",
    "Regulations",
    "ReplyMarks",
    "Result",
    "SettledTeamResult",
    "Side",
    "SubstantiveMarks",
    "Tab",
    "TabbitNoWinnerError",
    "TabbitRepeatedSpeakerError",
    "TabbitSpeakerNotAnnouncedError",
    "TabbitSpeechTotalError",
    "TabbitTooManyRoundsError",
    "TeamMarks",
    "TeamResult",
    "TeamSpeakers",
    "TooManySubstitutes",
    "UnopposedTeamResult",
    "Walkover",
    "WalkoverTeamResult",
    "check_draw_in_advance",
    "draw",
    "draw_every_round",
    "rank_teams",
    "rules",
]
