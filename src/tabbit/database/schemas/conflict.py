from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.team import Team


@final
@dataclass(frozen=True, slots=True)
class JudgeInstitutionConflict:
    institution: Institution
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class JudgeSpeakerConflict:
    speaker: Speaker
    team: Team
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class SpeakerInstitutionConflict:
    institution: Institution
    kind: ConflictKind
