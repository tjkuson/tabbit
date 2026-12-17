"""The rules for who can judge whom."""

import enum
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final
from typing import assert_never
from typing import final

ALLOWED_BASE_SCORES: Final = range(1, 11)


@final
class JudgeRole(enum.StrEnum):
    """What a judge does in a debate. A trainee does not have a vote."""

    CHAIR = "chair"
    PANELLIST = "panellist"
    TRAINEE = "trainee"


@final
class ConflictLevel(enum.StrEnum):
    """Whether a judge with a conflict can still judge if nobody better is free."""

    NEVER = "never"
    AVOID = "avoid"


@final
class SameInstitutionRule(enum.StrEnum):
    """What a tournament does if a judge and a speaker are from one institution."""

    NEVER = "never"
    AVOID = "avoid"
    IGNORE = "ignore"


@final
@dataclass(frozen=True, slots=True)
class Speaker:
    id: int
    team_id: int
    institution_id: int | None


@final
@dataclass(frozen=True, slots=True)
class SameInstitution:
    """The judge and the speaker are from the same institution."""

    institution_id: int
    level: ConflictLevel

    def covers(self, speaker: Speaker) -> bool:
        return speaker.institution_id == self.institution_id


@final
@dataclass(frozen=True, slots=True)
class InstitutionConflict:
    """A conflict was recorded between the judge and the speaker's institution."""

    institution_id: int
    kind_id: int
    level: ConflictLevel

    def covers(self, speaker: Speaker) -> bool:
        return speaker.institution_id == self.institution_id


@final
@dataclass(frozen=True, slots=True)
class SpeakerConflict:
    """A conflict was recorded between the judge and the speaker."""

    speaker_id: int
    kind_id: int
    level: ConflictLevel

    def covers(self, speaker: Speaker) -> bool:
        return speaker.id == self.speaker_id


type RecordedConflict = InstitutionConflict | SpeakerConflict
type Reason = SameInstitution | RecordedConflict


@final
@dataclass(frozen=True, slots=True)
class Conflict:
    """One reason why a judge should not judge a speaker."""

    judge_id: int
    speaker: Speaker
    reason: Reason


@final
@dataclass(frozen=True, slots=True)
class Judge:
    id: int
    institution_id: int | None
    recorded_conflicts: Sequence[RecordedConflict]

    def reasons(self, same_institution_rule: SameInstitutionRule) -> list[Reason]:
        """List the judge's recorded conflicts, and any with their own institution."""
        if self.institution_id is None:
            return [*self.recorded_conflicts]

        match same_institution_rule:
            case SameInstitutionRule.NEVER:
                level = ConflictLevel.NEVER
            case SameInstitutionRule.AVOID:
                level = ConflictLevel.AVOID
            case SameInstitutionRule.IGNORE:
                return [*self.recorded_conflicts]
            case _:  # pragma: no cover
                assert_never(same_institution_rule)
        return [SameInstitution(self.institution_id, level), *self.recorded_conflicts]


def find_conflicts(
    judges: Iterable[Judge],
    speakers: Collection[Speaker],
    same_institution_rule: SameInstitutionRule,
) -> list[Conflict]:
    """List every conflict between a judge and a speaker, one for each reason."""
    return [
        Conflict(judge_id=judge.id, speaker=speaker, reason=reason)
        for judge in judges
        for reason in judge.reasons(same_institution_rule)
        for speaker in speakers
        if reason.covers(speaker)
    ]
