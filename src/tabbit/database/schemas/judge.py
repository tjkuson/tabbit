from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.conflict import JudgeInstitutionConflict
from tabbit.database.schemas.conflict import JudgeSpeakerConflict
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.institution import Institution
from tabbit.debating.debates import DebateId
from tabbit.debating.judges import Availability
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import Place
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class JudgeCreate:
    tournament_id: int
    institution_id: int | None
    name: str
    highest_role: JudgeRole
    base_score: int


@final
@dataclass(frozen=True, slots=True)
class Judge:
    id: int
    tournament_id: int
    institution_id: int | None
    name: str
    highest_role: JudgeRole
    base_score: int


@final
@dataclass(frozen=True, slots=True)
class JudgeJudgeConflict:
    """A judge's conflict with another judge, who is the one given."""

    id: int
    judge: Judge
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class JudgeDetails:
    id: int
    tournament_id: int
    institution: Institution | None
    name: str
    highest_role: JudgeRole
    base_score: int
    institution_conflicts: Sequence[JudgeInstitutionConflict]
    speaker_conflicts: Sequence[JudgeSpeakerConflict]
    judge_conflicts: Sequence[JudgeJudgeConflict]


@final
@dataclass(frozen=True, slots=True)
class JudgePatch:
    institution_id: int | Unset | None = Unset
    name: str | Unset = Unset
    highest_role: JudgeRole | Unset = Unset
    base_score: int | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ScoreChange:
    round_id: int
    score: int


@final
@dataclass(frozen=True, slots=True)
class JudgeAvailability:
    judge: Judge
    availability: Availability
    score_in_round: int


@final
@dataclass(frozen=True, slots=True)
class JudgePlace:
    """Where a judge is in a round. A free judge can be on a forfeited debate."""

    judge: Judge
    availability: Availability
    score_in_round: int
    place: Place
    is_free: bool
    other_roles: Sequence[JudgeRole]
    has_given_ballot: bool
    accepted_conflicts: Sequence[Conflict]
    unaccepted_conflicts: Sequence[Conflict]


@final
@dataclass(frozen=True, slots=True)
class RoundPanels:
    places: Sequence[JudgePlace]
    roles_to_join: Mapping[DebateId, Sequence[JudgeRole]]
