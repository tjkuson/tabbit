"""The tables of the database.

A table repeats a column of a row that it points to where a constraint needs it.
"""

from tabbit.database.models._australs import AustralsIronPersonTeam
from tabbit.database.models._australs import AustralsMark
from tabbit.database.models._australs import AustralsPanelDecision
from tabbit.database.models._australs import AustralsSpeech
from tabbit.database.models._australs import AustralsTournament
from tabbit.database.models._base import Base
from tabbit.database.models._british_parliamentary import (
    BritishParliamentaryAdvancingTeam,
)
from tabbit.database.models._british_parliamentary import (
    BritishParliamentaryEliminationResult,
)
from tabbit.database.models._british_parliamentary import (
    BritishParliamentaryPreliminaryResult,
)
from tabbit.database.models._british_parliamentary import BritishParliamentarySpeech
from tabbit.database.models._british_parliamentary import BritishParliamentaryTournament
from tabbit.database.models._shared import AbsentJudge
from tabbit.database.models._shared import AcceptedJudgeInstitutionConflict
from tabbit.database.models._shared import AcceptedJudgeJudgeConflict
from tabbit.database.models._shared import AcceptedJudgeSpeakerConflict
from tabbit.database.models._shared import AcceptedSameInstitution
from tabbit.database.models._shared import AcceptedSharedInstitution
from tabbit.database.models._shared import AcceptedSpeakerInstitutionConflict
from tabbit.database.models._shared import AnnouncedDebate
from tabbit.database.models._shared import AnnouncedDraw
from tabbit.database.models._shared import AnnouncedJudge
from tabbit.database.models._shared import AnnouncedTeam
from tabbit.database.models._shared import Ballot
from tabbit.database.models._shared import BreakCategory
from tabbit.database.models._shared import BreakCategoryTag
from tabbit.database.models._shared import BreakCategoryTagRule
from tabbit.database.models._shared import BreakDebate
from tabbit.database.models._shared import BreakingJudge
from tabbit.database.models._shared import BreakingTeam
from tabbit.database.models._shared import BreakRound
from tabbit.database.models._shared import ConflictKind
from tabbit.database.models._shared import Debate
from tabbit.database.models._shared import DebateJudge
from tabbit.database.models._shared import DebatePosition
from tabbit.database.models._shared import DebateResult
from tabbit.database.models._shared import DebateRoom
from tabbit.database.models._shared import DebateTeam
from tabbit.database.models._shared import ExcludedTeam
from tabbit.database.models._shared import Feedback
from tabbit.database.models._shared import FeedbackFromJudge
from tabbit.database.models._shared import FeedbackFromTeam
from tabbit.database.models._shared import Institution
from tabbit.database.models._shared import Judge
from tabbit.database.models._shared import JudgeInstitutionConflict
from tabbit.database.models._shared import JudgeJudgeConflict
from tabbit.database.models._shared import JudgeScoreChange
from tabbit.database.models._shared import JudgeSpeakerConflict
from tabbit.database.models._shared import Motion
from tabbit.database.models._shared import PanelDecision
from tabbit.database.models._shared import PanelMember
from tabbit.database.models._shared import PassedOverTeam
from tabbit.database.models._shared import RecordedConflict
from tabbit.database.models._shared import Room
from tabbit.database.models._shared import Round
from tabbit.database.models._shared import Ruling
from tabbit.database.models._shared import RulingWinner
from tabbit.database.models._shared import Speaker
from tabbit.database.models._shared import SpeakerInstitutionConflict
from tabbit.database.models._shared import SpeakerTag
from tabbit.database.models._shared import Tag
from tabbit.database.models._shared import Team
from tabbit.database.models._shared import TeamWithdrawal
from tabbit.database.models._shared import TiedTeam
from tabbit.database.models._shared import Toss
from tabbit.database.models._shared import Tournament
from tabbit.database.models._shared import TournamentStart
from tabbit.database.models._shared import UnavailableJudge
from tabbit.database.models._shared import UnavailableRoom
from tabbit.database.models._shared import UnavailableTeam
from tabbit.database.models._shared import is_decided
from tabbit.database.models._shared import is_forfeit
from tabbit.database.models._shared import is_judge_taking_part
from tabbit.database.models._shared import is_judged
from tabbit.database.models._shared import is_withdrawn_from
from tabbit.database.models._wsdc import WsdcAbsentTeam
from tabbit.database.models._wsdc import WsdcAnnouncedSpeaker
from tabbit.database.models._wsdc import WsdcMarks
from tabbit.database.models._wsdc import WsdcPanelDecision
from tabbit.database.models._wsdc import WsdcSpeech
from tabbit.database.models._wsdc import WsdcTournament
from tabbit.database.models._wsdc import WsdcWalkover

__all__ = [
    "AbsentJudge",
    "AcceptedJudgeInstitutionConflict",
    "AcceptedJudgeJudgeConflict",
    "AcceptedJudgeSpeakerConflict",
    "AcceptedSameInstitution",
    "AcceptedSharedInstitution",
    "AcceptedSpeakerInstitutionConflict",
    "AnnouncedDebate",
    "AnnouncedDraw",
    "AnnouncedJudge",
    "AnnouncedTeam",
    "AustralsIronPersonTeam",
    "AustralsMark",
    "AustralsPanelDecision",
    "AustralsSpeech",
    "AustralsTournament",
    "Ballot",
    "Base",
    "BreakCategory",
    "BreakCategoryTag",
    "BreakCategoryTagRule",
    "BreakDebate",
    "BreakRound",
    "BreakingJudge",
    "BreakingTeam",
    "BritishParliamentaryAdvancingTeam",
    "BritishParliamentaryEliminationResult",
    "BritishParliamentaryPreliminaryResult",
    "BritishParliamentarySpeech",
    "BritishParliamentaryTournament",
    "ConflictKind",
    "Debate",
    "DebateJudge",
    "DebatePosition",
    "DebateResult",
    "DebateRoom",
    "DebateTeam",
    "ExcludedTeam",
    "Feedback",
    "FeedbackFromJudge",
    "FeedbackFromTeam",
    "Institution",
    "Judge",
    "JudgeInstitutionConflict",
    "JudgeJudgeConflict",
    "JudgeScoreChange",
    "JudgeSpeakerConflict",
    "Motion",
    "PanelDecision",
    "PanelMember",
    "PassedOverTeam",
    "RecordedConflict",
    "Room",
    "Round",
    "Ruling",
    "RulingWinner",
    "Speaker",
    "SpeakerInstitutionConflict",
    "SpeakerTag",
    "Tag",
    "Team",
    "TeamWithdrawal",
    "TiedTeam",
    "Toss",
    "Tournament",
    "TournamentStart",
    "UnavailableJudge",
    "UnavailableRoom",
    "UnavailableTeam",
    "WsdcAbsentTeam",
    "WsdcAnnouncedSpeaker",
    "WsdcMarks",
    "WsdcPanelDecision",
    "WsdcSpeech",
    "WsdcTournament",
    "WsdcWalkover",
    "is_decided",
    "is_forfeit",
    "is_judge_taking_part",
    "is_judged",
    "is_withdrawn_from",
]
