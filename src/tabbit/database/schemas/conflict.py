from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.team import Team
from tabbit.exceptions import TabbitError


@final
@dataclass(frozen=True, slots=True)
class JudgeInstitutionConflict:
    id: int
    institution: Institution
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class JudgeSpeakerConflict:
    id: int
    speaker: Speaker
    team: Team
    kind: ConflictKind


@final
@dataclass(frozen=True, slots=True)
class SpeakerInstitutionConflict:
    id: int
    institution: Institution
    kind: ConflictKind


@final
class TabbitSameJudgeError(TabbitError, ValueError):
    pass


@final
@dataclass(frozen=True, slots=True)
class JudgeAndInstitution:
    judge_id: int
    institution_id: int


@final
@dataclass(frozen=True, slots=True)
class JudgeAndSpeaker:
    judge_id: int
    speaker_id: int


@final
@dataclass(frozen=True, slots=True)
class SpeakerAndInstitution:
    speaker_id: int
    institution_id: int


@final
@dataclass(frozen=True, slots=True)
class JudgeAndJudge:
    judge_ids: frozenset[int]

    def __post_init__(self) -> None:
        if len(self.judge_ids) != 2:
            raise TabbitSameJudgeError("The conflict must be between two judges.")


type ConflictParties = (
    JudgeAndInstitution | JudgeAndSpeaker | SpeakerAndInstitution | JudgeAndJudge
)


@final
@dataclass(frozen=True, slots=True)
class RecordedConflictCreate:
    kind_id: int
    between: ConflictParties


@final
@dataclass(frozen=True, slots=True)
class RecordedConflict:
    id: int
    tournament_id: int
    kind_id: int
    between: ConflictParties


@final
@dataclass(frozen=True, slots=True)
class ListRecordedConflictsQuery:
    tournament_id: int
    judge_id: int | None = None
    speaker_id: int | None = None
