from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import RootModel

from tabbit.debating import judges
from tabbit.debating.judges import ConflictLevel
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class JudgeInstitutionConflict(BaseModel):
    """A judge's conflict with an institution."""

    institution_id: int = Field(
        description="The institution ID.",
        examples=[42],
    )
    kind_id: int = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class JudgeSpeakerConflict(BaseModel):
    """A judge's conflict with one speaker."""

    speaker_id: int = Field(
        description="The speaker ID.",
        examples=[42],
    )
    kind_id: int = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class JudgeJudgeConflict(BaseModel):
    """A judge's conflict with another judge."""

    judge_id: int = Field(
        description="The ID of the other judge.",
        examples=[42],
    )
    kind_id: int = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class SpeakerInstitutionConflict(BaseModel):
    """A speaker's conflict with an institution."""

    institution_id: int = Field(
        description="The institution ID.",
        examples=[42],
    )
    kind_id: int = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class SameInstitutionReason(BaseModel):
    """They are from the same institution, so the tournament's rule applies."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["same_institution"]
    institution_id: StrictPositiveInt64 = Field(
        description="The ID of the institution that they are both from.",
        examples=[42],
    )


@final
class JudgeInstitutionConflictReason(BaseModel):
    """A conflict was recorded between the judge and an institution.

    The speaker is from the institution, or has a conflict with it too.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_institution_conflict"]
    institution_id: StrictPositiveInt64 = Field(
        description="The institution ID.",
        examples=[42],
    )
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class JudgeSpeakerConflictReason(BaseModel):
    """A conflict was recorded between the judge and the speaker."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_speaker_conflict"]
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class SpeakerInstitutionConflictReason(BaseModel):
    """A conflict was recorded between the speaker and an institution.

    The judge is from the institution, or has a conflict with it too.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["speaker_institution_conflict"]
    institution_id: StrictPositiveInt64 = Field(
        description="The institution ID.",
        examples=[42],
    )
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class JudgeJudgeConflictReason(BaseModel):
    """A conflict was recorded between the two judges."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_judge_conflict"]
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class SharedInstitutionReason(BaseModel):
    """The two judges share an institution, so the tournament's rule applies.

    Each of them is from it, or has a conflict with it.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["shared_institution"]
    institution_id: StrictPositiveInt64 = Field(
        description="The ID of the institution that they share.",
        examples=[42],
    )


type ConflictWithSpeakerReason = Annotated[
    SameInstitutionReason
    | JudgeInstitutionConflictReason
    | JudgeSpeakerConflictReason
    | SpeakerInstitutionConflictReason,
    Field(discriminator="type"),
]

type ConflictWithJudgeReason = Annotated[
    SharedInstitutionReason | JudgeJudgeConflictReason,
    Field(discriminator="type"),
]


@final
class ConflictWithSpeaker(BaseModel):
    """One reason why a judge should not judge a speaker."""

    type: Literal["with_speaker"]
    judge_id: int = Field(
        description="The judge ID.",
        examples=[42],
    )
    speaker_id: int = Field(
        description="The speaker ID.",
        examples=[42],
    )
    team_id: int = Field(
        description="The ID of the speaker's team.",
        examples=[42],
    )
    level: ConflictLevel = Field(
        description=(
            "Whether the judge should not judge the speaker at all, or only if "
            "nobody better is free."
        ),
        examples=[ConflictLevel.NEVER],
    )
    reason: ConflictWithSpeakerReason = Field(
        description="Where the conflict comes from.",
    )

    @classmethod
    def from_domain(cls, conflict: judges.ConflictWithSpeaker) -> Self:
        match conflict.reason:
            case judges.SameInstitution(institution_id=institution_id):
                reason = SameInstitutionReason(
                    type="same_institution",
                    institution_id=institution_id,
                )
            case judges.JudgeInstitutionConflict(
                institution_id=institution_id,
                kind_id=kind_id,
            ):
                reason = JudgeInstitutionConflictReason(
                    type="judge_institution_conflict",
                    institution_id=institution_id,
                    kind_id=kind_id,
                )
            case judges.JudgeSpeakerConflict(kind_id=kind_id):
                reason = JudgeSpeakerConflictReason(
                    type="judge_speaker_conflict",
                    kind_id=kind_id,
                )
            case judges.SpeakerInstitutionConflict(
                institution_id=institution_id,
                kind_id=kind_id,
            ):
                reason = SpeakerInstitutionConflictReason(
                    type="speaker_institution_conflict",
                    institution_id=institution_id,
                    kind_id=kind_id,
                )
            case _:  # pragma: no cover
                assert_never(conflict.reason)
        return cls(
            type="with_speaker",
            judge_id=conflict.judge_id,
            speaker_id=conflict.speaker.id,
            team_id=conflict.speaker.team_id,
            level=conflict.level,
            reason=reason,
        )


@final
class ConflictWithJudge(BaseModel):
    """One reason why a judge should not be on a debate with another judge.

    Each of the two judges has the conflict with the other.
    """

    type: Literal["with_judge"]
    judge_id: int = Field(
        description="The judge ID.",
        examples=[42],
    )
    other_judge_id: int = Field(
        description="The ID of the other judge.",
        examples=[43],
    )
    level: ConflictLevel = Field(
        description=(
            "Whether the judges should not be on a debate together at all, or only "
            "if nobody better is free."
        ),
        examples=[ConflictLevel.NEVER],
    )
    reason: ConflictWithJudgeReason = Field(
        description="Where the conflict comes from.",
    )

    @classmethod
    def from_domain(cls, conflict: judges.ConflictWithJudge) -> Self:
        match conflict.reason:
            case judges.SharedInstitution(institution_id=institution_id):
                reason = SharedInstitutionReason(
                    type="shared_institution",
                    institution_id=institution_id,
                )
            case judges.JudgeJudgeConflict(kind_id=kind_id):
                reason = JudgeJudgeConflictReason(
                    type="judge_judge_conflict",
                    kind_id=kind_id,
                )
            case _:  # pragma: no cover
                assert_never(conflict.reason)
        return cls(
            type="with_judge",
            judge_id=conflict.judge_id,
            other_judge_id=conflict.other_judge_id,
            level=conflict.level,
            reason=reason,
        )


@final
class Conflict(
    RootModel[
        Annotated[ConflictWithSpeaker | ConflictWithJudge, Field(discriminator="type")]
    ],
):
    """One reason why a judge should not be on a debate with someone who is on it."""

    @classmethod
    def from_domain(cls, conflict: judges.Conflict) -> Self:
        match conflict:
            case judges.ConflictWithSpeaker():
                return cls(ConflictWithSpeaker.from_domain(conflict))
            case judges.ConflictWithJudge():
                return cls(ConflictWithJudge.from_domain(conflict))
            case _:  # pragma: no cover
                assert_never(conflict)
