from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating.feedback import Owed
from tabbit.debating.feedback import Path
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class FeedbackCreate:
    debate_id: int
    path: Path
    score: int
    comments: str


@final
@dataclass(frozen=True, slots=True)
class FeedbackPatch:
    score: int | Unset = Unset
    comments: str | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class Feedback:
    """A giver's feedback on a judge.

    `is_taken` says whether the tournament takes it, as the debate is now.
    """

    id: int
    round_id: int
    debate_id: int
    path: Path
    is_taken: bool
    score: int
    comments: str


@final
@dataclass(frozen=True, slots=True)
class ListFeedbackQuery:
    tournament_id: int
    round_id: int | None = None
    debate_id: int | None = None
    judge_id: int | None = None
    from_team_id: int | None = None
    from_judge_id: int | None = None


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
