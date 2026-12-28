"""Debates by the rules of the World Schools Debating Championships."""

from tabbit.debating.wsdc._debates import Debate
from tabbit.debating.wsdc._debates import EliminationDebate
from tabbit.debating.wsdc._debates import EliminationDebateBeforeToss
from tabbit.debating.wsdc._debates import PreliminaryDebate
from tabbit.debating.wsdc._debates import TabbitNoWinnerError
from tabbit.debating.wsdc._debates import decide
from tabbit.debating.wsdc._draw import EarlierRound
from tabbit.debating.wsdc._draw import draw
from tabbit.debating.wsdc._draw_in_advance import TabbitTooManyRoundsError
from tabbit.debating.wsdc._draw_in_advance import check_draw_in_advance
from tabbit.debating.wsdc._draw_in_advance import draw_every_round
from tabbit.debating.wsdc._marks import JudgeBallot
from tabbit.debating.wsdc._marks import MarkRange
from tabbit.debating.wsdc._marks import ReplyMarks
from tabbit.debating.wsdc._marks import SubstantiveMarks
from tabbit.debating.wsdc._marks import TabbitMarksError
from tabbit.debating.wsdc._marks import TabbitSpeechTotalError
from tabbit.debating.wsdc._marks import TabbitTiedBallotError
from tabbit.debating.wsdc._marks import TeamMarks
from tabbit.debating.wsdc._regulations import BallotCount
from tabbit.debating.wsdc._regulations import DrawMethod
from tabbit.debating.wsdc._regulations import Regulations
from tabbit.debating.wsdc._results import Forfeit
from tabbit.debating.wsdc._results import JudgedTeamResult
from tabbit.debating.wsdc._results import NoSeniorJudge
from tabbit.debating.wsdc._results import PanelDecision
from tabbit.debating.wsdc._results import Result
from tabbit.debating.wsdc._results import SettledTeamResult
from tabbit.debating.wsdc._results import SpeechKind
from tabbit.debating.wsdc._results import TabbitNoSeniorJudgeError
from tabbit.debating.wsdc._results import TabbitRepeatedSpeakerError
from tabbit.debating.wsdc._results import TabbitSpeakerNotAnnouncedError
from tabbit.debating.wsdc._results import TeamResult
from tabbit.debating.wsdc._results import TeamSpeakers
from tabbit.debating.wsdc._results import UnopposedTeamResult
from tabbit.debating.wsdc._results import Walkover
from tabbit.debating.wsdc._results import WalkoverTeamResult
from tabbit.debating.wsdc._sides import Side
from tabbit.debating.wsdc._sides import Sides
from tabbit.debating.wsdc._standings import SpeakerScore
from tabbit.debating.wsdc._standings import SpeakerStanding
from tabbit.debating.wsdc._standings import TeamScore
from tabbit.debating.wsdc._standings import TeamStanding
from tabbit.debating.wsdc._standings import rank_speakers
from tabbit.debating.wsdc._standings import rank_teams

__all__ = [
    "BallotCount",
    "Debate",
    "DrawMethod",
    "EarlierRound",
    "EliminationDebate",
    "EliminationDebateBeforeToss",
    "Forfeit",
    "JudgeBallot",
    "JudgedTeamResult",
    "MarkRange",
    "NoSeniorJudge",
    "PanelDecision",
    "PreliminaryDebate",
    "Regulations",
    "ReplyMarks",
    "Result",
    "SettledTeamResult",
    "Side",
    "Sides",
    "SpeakerScore",
    "SpeakerStanding",
    "SpeechKind",
    "SubstantiveMarks",
    "TabbitMarksError",
    "TabbitNoSeniorJudgeError",
    "TabbitNoWinnerError",
    "TabbitRepeatedSpeakerError",
    "TabbitSpeakerNotAnnouncedError",
    "TabbitSpeechTotalError",
    "TabbitTiedBallotError",
    "TabbitTooManyRoundsError",
    "TeamMarks",
    "TeamResult",
    "TeamScore",
    "TeamSpeakers",
    "TeamStanding",
    "UnopposedTeamResult",
    "Walkover",
    "WalkoverTeamResult",
    "check_draw_in_advance",
    "decide",
    "draw",
    "draw_every_round",
    "rank_speakers",
    "rank_teams",
]
