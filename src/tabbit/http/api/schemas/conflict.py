from typing import Annotated
from typing import Literal
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating import judges
from tabbit.debating.judges import ConflictLevel
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class InstitutionConflict(BaseModel):
    """A judge's conflict with every speaker from an institution."""

    institution_id: int = Field(
        description="The institution ID.",
        examples=[42],
    )
    kind_id: int = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class SpeakerConflict(BaseModel):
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
class SameInstitutionReason(BaseModel):
    """They are from the same institution, so the tournament's rule applies."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["same_institution"]
    institution_id: StrictPositiveInt64 = Field(
        description="The ID of the institution that they are both from.",
        examples=[42],
    )


@final
class InstitutionConflictReason(BaseModel):
    """A conflict was recorded between the judge and the speaker's institution."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["institution_conflict"]
    institution_id: StrictPositiveInt64 = Field(
        description="The ID of the speaker's institution.",
        examples=[42],
    )
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


@final
class SpeakerConflictReason(BaseModel):
    """A conflict was recorded between the judge and the speaker."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["speaker_conflict"]
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict.",
        examples=[42],
    )


type ConflictReason = Annotated[
    SameInstitutionReason | InstitutionConflictReason | SpeakerConflictReason,
    Field(discriminator="type"),
]


@final
class Conflict(BaseModel):
    """One reason why a judge should not judge a speaker."""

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
    reason: ConflictReason = Field(description="Where the conflict comes from.")

    @classmethod
    def from_domain(cls, conflict: judges.Conflict) -> Conflict:
        match conflict.reason:
            case judges.SameInstitution(institution_id=institution_id):
                reason = SameInstitutionReason(
                    type="same_institution",
                    institution_id=institution_id,
                )
            case judges.InstitutionConflict(
                institution_id=institution_id,
                kind_id=kind_id,
            ):
                reason = InstitutionConflictReason(
                    type="institution_conflict",
                    institution_id=institution_id,
                    kind_id=kind_id,
                )
            case judges.SpeakerConflict(kind_id=kind_id):
                reason = SpeakerConflictReason(type="speaker_conflict", kind_id=kind_id)
            case _:  # pragma: no cover
                assert_never(conflict.reason)
        return cls(
            judge_id=conflict.judge_id,
            speaker_id=conflict.speaker.id,
            team_id=conflict.speaker.team_id,
            level=conflict.level,
            reason=reason,
        )
