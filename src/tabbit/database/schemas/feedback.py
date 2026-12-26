from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import Owed
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole


@final
@dataclass(frozen=True, slots=True)
class FeedbackContent:
    score: int
    comments: str


@final
@dataclass(frozen=True, slots=True)
class FeedbackFromTeam:
    debate_id: int
    round_id: int
    team_id: int
    judge_id: int
    judge_role: JudgeRole
    is_taken: bool
    score: int
    comments: str

    @property
    def path(self) -> Path:
        return Path(FromTeam(self.team_id), JudgeId(self.judge_id))


@final
@dataclass(frozen=True, slots=True)
class FeedbackFromJudge:
    debate_id: int
    round_id: int
    giver_id: int
    giver_role: JudgeRole
    judge_id: int
    judge_role: JudgeRole
    is_taken: bool
    score: int
    comments: str

    @property
    def path(self) -> Path:
        return Path(FromJudge(JudgeId(self.giver_id)), JudgeId(self.judge_id))


@final
@dataclass(frozen=True, slots=True)
class MissingFeedback:
    debate_id: int
    owed: Owed


@final
@dataclass(frozen=True, slots=True)
class FeedbackScores:
    """The scores that feedback gave a judge, each in the order the rounds are held.

    Feedback that the tournament does not take is left out.
    """

    from_teams: Sequence[int]
    from_judges: Sequence[int]
