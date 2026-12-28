"""Debates by the rules of the Asia Pacific Intervarsity Debating Championship."""

from tabbit.debating.formats.australs._debates import Debate
from tabbit.debating.formats.australs._debates import EliminationDebate
from tabbit.debating.formats.australs._debates import EliminationDebateBeforeToss
from tabbit.debating.formats.australs._debates import PreliminaryDebate
from tabbit.debating.formats.australs._debates import TabbitIronPersonError
from tabbit.debating.formats.australs._marks import MarkingScale
from tabbit.debating.formats.australs._marks import TabbitMarkLimitError
from tabbit.debating.formats.australs._marks import TabbitTotalsCannotDifferError
from tabbit.debating.formats.australs._marks import TeamMarks
from tabbit.debating.formats.australs._regulations import PullUp
from tabbit.debating.formats.australs._regulations import Regulations
from tabbit.debating.formats.australs._regulations import TeamRanking
from tabbit.debating.formats.australs._regulations import usual_institution_cap
from tabbit.debating.formats.australs._results import BallotSet
from tabbit.debating.formats.australs._results import IronPersonPermission
from tabbit.debating.formats.australs._results import JudgedTeamResult
from tabbit.debating.formats.australs._results import NotIronPerson
from tabbit.debating.formats.australs._results import PanelDecision
from tabbit.debating.formats.australs._results import RefusedMark
from tabbit.debating.formats.australs._results import Result
from tabbit.debating.formats.australs._results import TabbitIronPersonPermissionError
from tabbit.debating.formats.australs._results import TabbitMarksNotAllowedError
from tabbit.debating.formats.australs._results import TabbitReplySpeakerError
from tabbit.debating.formats.australs._results import TabbitTooManySpeechesError
from tabbit.debating.formats.australs._results import TeamResult
from tabbit.debating.formats.australs._results import TeamSpeakers
from tabbit.debating.formats.australs._rules import rules
from tabbit.debating.formats.australs._sides import Side
from tabbit.debating.formats.australs._tab import IronPersonWithoutPermission
from tabbit.debating.formats.australs._tab import Tab
from tabbit.debating.formats.australs._tab import TooManyIronPersonRounds

__all__ = [
    "BallotSet",
    "Debate",
    "EliminationDebate",
    "EliminationDebateBeforeToss",
    "IronPersonPermission",
    "IronPersonWithoutPermission",
    "JudgedTeamResult",
    "MarkingScale",
    "NotIronPerson",
    "PanelDecision",
    "PreliminaryDebate",
    "PullUp",
    "RefusedMark",
    "Regulations",
    "Result",
    "Side",
    "Tab",
    "TabbitIronPersonError",
    "TabbitIronPersonPermissionError",
    "TabbitMarkLimitError",
    "TabbitMarksNotAllowedError",
    "TabbitReplySpeakerError",
    "TabbitTooManySpeechesError",
    "TabbitTotalsCannotDifferError",
    "TeamMarks",
    "TeamRanking",
    "TeamResult",
    "TeamSpeakers",
    "TooManyIronPersonRounds",
    "rules",
    "usual_institution_cap",
]
