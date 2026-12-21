"""Judge database schemas."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.conflict import JudgeInstitutionConflict
from tabbit.database.schemas.conflict import JudgeSpeakerConflict
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.institution import Institution
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import Place
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class JudgeCreate:
    """Schema for creating a judge."""

    tournament_id: int
    institution_id: int | None
    name: str
    highest_role: JudgeRole
    base_score: int


@final
@dataclass(frozen=True, slots=True)
class Judge:
    """Schema for a judge with ID."""

    id: int
    tournament_id: int
    institution_id: int | None
    name: str
    highest_role: JudgeRole
    base_score: int


@final
@dataclass(frozen=True, slots=True)
class JudgeJudgeConflict:
    """Schema for a judge's conflict with another judge, who is the one given."""

    judge: Judge
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class JudgeDetails:
    """Schema for a judge with their institution and recorded conflicts."""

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
    """Schema for partially updating a judge."""

    institution_id: int | Unset | None = Unset
    name: str | Unset = Unset
    highest_role: JudgeRole | Unset = Unset
    base_score: int | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListJudgesQuery:
    """Schema for listing judges with filters."""

    offset: int
    limit: int
    name: str | None = None
    tournament_id: int | None = None


@final
@dataclass(frozen=True, slots=True)
class JudgeAvailability:
    """Schema for whether a judge can judge in a round."""

    judge: Judge
    is_available: bool


@final
@dataclass(frozen=True, slots=True)
class JudgePlace:
    """Schema for where a judge is in a round, and their conflicts with that debate."""

    judge: Judge
    is_available: bool
    place: Place
    accepted_conflicts: Sequence[Conflict]
    unaccepted_conflicts: Sequence[Conflict]
