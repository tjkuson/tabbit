from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating import judges
from tabbit.debating.judges import ConflictLevel
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class JudgeInstitutionConflict(BaseModel):
    institution_id: int = Field(examples=[42])
    kind_id: int = Field(examples=[42])


@final
class JudgeSpeakerConflict(BaseModel):
    speaker_id: int = Field(examples=[42])
    kind_id: int = Field(examples=[42])


@final
class JudgeJudgeConflict(BaseModel):
    judge_id: int = Field(examples=[42])
    kind_id: int = Field(examples=[42])


@final
class SpeakerInstitutionConflict(BaseModel):
    institution_id: int = Field(examples=[42])
    kind_id: int = Field(examples=[42])


@final
class SameInstitutionReason(BaseModel):
    """The judge is from the speaker's institution, so the tournament's rule applies."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["same_institution"]
    institution_id: StrictPositiveInt64 = Field(examples=[42])

    @classmethod
    def from_domain(cls, reason: judges.SameInstitution) -> Self:
        return cls(type="same_institution", institution_id=reason.institution_id)

    def to_domain(self) -> judges.SameInstitution:
        return judges.SameInstitution(institution_id=self.institution_id)


@final
class JudgeInstitutionConflictReason(BaseModel):
    """A conflict was recorded between the judge and an institution.

    The speaker is from the institution, or has a conflict with it too.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_institution_conflict"]
    institution_id: StrictPositiveInt64 = Field(examples=[42])
    kind_id: StrictPositiveInt64 = Field(examples=[42])

    @classmethod
    def from_domain(cls, reason: judges.JudgeInstitutionConflict) -> Self:
        return cls(
            type="judge_institution_conflict",
            institution_id=reason.institution_id,
            kind_id=reason.kind_id,
        )

    def to_domain(self) -> judges.JudgeInstitutionConflict:
        return judges.JudgeInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )


@final
class JudgeSpeakerConflictReason(BaseModel):
    """A conflict was recorded between the judge and the speaker."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_speaker_conflict"]
    kind_id: StrictPositiveInt64 = Field(examples=[42])

    @classmethod
    def from_domain(cls, reason: judges.JudgeSpeakerConflict) -> Self:
        return cls(type="judge_speaker_conflict", kind_id=reason.kind_id)

    def to_domain(self) -> judges.JudgeSpeakerConflict:
        return judges.JudgeSpeakerConflict(kind_id=self.kind_id)


@final
class SpeakerInstitutionConflictReason(BaseModel):
    """A conflict was recorded between the speaker and an institution.

    The judge is from the institution, or has a conflict with it too.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["speaker_institution_conflict"]
    institution_id: StrictPositiveInt64 = Field(examples=[42])
    kind_id: StrictPositiveInt64 = Field(examples=[42])

    @classmethod
    def from_domain(cls, reason: judges.SpeakerInstitutionConflict) -> Self:
        return cls(
            type="speaker_institution_conflict",
            institution_id=reason.institution_id,
            kind_id=reason.kind_id,
        )

    def to_domain(self) -> judges.SpeakerInstitutionConflict:
        return judges.SpeakerInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )


@final
class JudgeJudgeConflictReason(BaseModel):
    """A conflict was recorded between the two judges."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_judge_conflict"]
    kind_id: StrictPositiveInt64 = Field(examples=[42])

    @classmethod
    def from_domain(cls, reason: judges.JudgeJudgeConflict) -> Self:
        return cls(type="judge_judge_conflict", kind_id=reason.kind_id)

    def to_domain(self) -> judges.JudgeJudgeConflict:
        return judges.JudgeJudgeConflict(kind_id=self.kind_id)


@final
class SharedInstitutionReason(BaseModel):
    """The two judges share an institution, so the tournament's rule applies.

    Each of them is from it, or has a conflict with it.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["shared_institution"]
    institution_id: StrictPositiveInt64 = Field(examples=[42])

    @classmethod
    def from_domain(cls, reason: judges.SharedInstitution) -> Self:
        return cls(type="shared_institution", institution_id=reason.institution_id)

    def to_domain(self) -> judges.SharedInstitution:
        return judges.SharedInstitution(institution_id=self.institution_id)


type ConflictWithSpeakerReason = Annotated[
    SameInstitutionReason
    | JudgeInstitutionConflictReason
    | JudgeSpeakerConflictReason
    | SpeakerInstitutionConflictReason,
    Field(discriminator="type"),
]


def reason_with_speaker_from_domain(
    reason: judges.ReasonWithSpeaker,
) -> ConflictWithSpeakerReason:
    match reason:
        case judges.SameInstitution():
            return SameInstitutionReason.from_domain(reason)
        case judges.JudgeInstitutionConflict():
            return JudgeInstitutionConflictReason.from_domain(reason)
        case judges.JudgeSpeakerConflict():
            return JudgeSpeakerConflictReason.from_domain(reason)
        case judges.SpeakerInstitutionConflict():
            return SpeakerInstitutionConflictReason.from_domain(reason)
        case _:  # pragma: no cover
            assert_never(reason)


type ConflictWithJudgeReason = Annotated[
    SharedInstitutionReason | JudgeJudgeConflictReason,
    Field(discriminator="type"),
]


def reason_with_judge_from_domain(
    reason: judges.ReasonWithJudge,
) -> ConflictWithJudgeReason:
    match reason:
        case judges.SharedInstitution():
            return SharedInstitutionReason.from_domain(reason)
        case judges.JudgeJudgeConflict():
            return JudgeJudgeConflictReason.from_domain(reason)
        case _:  # pragma: no cover
            assert_never(reason)


@final
class ConflictWithSpeaker(BaseModel):
    """One reason why a judge should not judge a speaker."""

    type: Literal["with_speaker"]
    judge_id: int = Field(examples=[42])
    speaker_id: int = Field(examples=[42])
    team_id: int = Field(examples=[42])
    level: ConflictLevel = Field(
        description=(
            "Whether the judge should not judge the speaker at all, or only if "
            "nobody better is free."
        ),
        examples=[ConflictLevel.NEVER],
    )
    reason: ConflictWithSpeakerReason

    @classmethod
    def from_domain(cls, conflict: judges.ConflictWithSpeaker) -> Self:
        return cls(
            type="with_speaker",
            judge_id=conflict.judge_id,
            speaker_id=conflict.speaker.id,
            team_id=conflict.speaker.team_id,
            level=conflict.level,
            reason=reason_with_speaker_from_domain(conflict.reason),
        )


@final
class ConflictWithJudge(BaseModel):
    """One reason why a judge should not be on a debate with another judge.

    Each of the two judges has the conflict with the other.
    """

    type: Literal["with_judge"]
    judge_id: int = Field(examples=[42])
    other_judge_id: int = Field(examples=[43])
    level: ConflictLevel = Field(
        description=(
            "Whether the judges should not be on a debate together at all, or only "
            "if nobody better is free."
        ),
        examples=[ConflictLevel.NEVER],
    )
    reason: ConflictWithJudgeReason

    @classmethod
    def from_domain(cls, conflict: judges.ConflictWithJudge) -> Self:
        return cls(
            type="with_judge",
            judge_id=conflict.judge_id,
            other_judge_id=conflict.other_judge_id,
            level=conflict.level,
            reason=reason_with_judge_from_domain(conflict.reason),
        )


type Conflict = Annotated[
    ConflictWithSpeaker | ConflictWithJudge,
    Field(discriminator="type"),
]


def conflict_from_domain(conflict: judges.Conflict) -> Conflict:
    match conflict:
        case judges.ConflictWithSpeaker():
            return ConflictWithSpeaker.from_domain(conflict)
        case judges.ConflictWithJudge():
            return ConflictWithJudge.from_domain(conflict)
        case _:  # pragma: no cover
            assert_never(conflict)
