"""Conflict database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.team import Team


@final
@dataclass(frozen=True, slots=True)
class InstitutionConflict:
    """Schema for a judge's conflict with every speaker from an institution."""

    institution: Institution
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class SpeakerConflict:
    """Schema for a judge's conflict with one speaker."""

    speaker: Speaker
    team: Team
    kind: ConflictKind
