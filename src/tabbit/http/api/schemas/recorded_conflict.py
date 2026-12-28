from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import model_validator

from tabbit.database.schemas import conflict as db_schemas
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class JudgeAndInstitution(BaseModel):
    """The judge has the conflict with every speaker from the institution.

    They also have it with every speaker who has a conflict with the institution. The
    judge shares the institution with every other judge who is from it, or who has a
    conflict with it.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_and_institution"]
    judge_id: StrictPositiveInt64 = Field(examples=[42])
    institution_id: StrictPositiveInt64 = Field(examples=[7])

    @classmethod
    def from_schema(cls, between: db_schemas.JudgeAndInstitution) -> Self:
        return cls(
            type="judge_and_institution",
            judge_id=between.judge_id,
            institution_id=between.institution_id,
        )

    def to_schema(self) -> db_schemas.JudgeAndInstitution:
        return db_schemas.JudgeAndInstitution(
            judge_id=self.judge_id,
            institution_id=self.institution_id,
        )


@final
class JudgeAndSpeaker(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_and_speaker"]
    judge_id: StrictPositiveInt64 = Field(examples=[42])
    speaker_id: StrictPositiveInt64 = Field(examples=[7])

    @classmethod
    def from_schema(cls, between: db_schemas.JudgeAndSpeaker) -> Self:
        return cls(
            type="judge_and_speaker",
            judge_id=between.judge_id,
            speaker_id=between.speaker_id,
        )

    def to_schema(self) -> db_schemas.JudgeAndSpeaker:
        return db_schemas.JudgeAndSpeaker(
            judge_id=self.judge_id,
            speaker_id=self.speaker_id,
        )


@final
class SpeakerAndInstitution(BaseModel):
    """The speaker has the conflict with every judge from the institution.

    They also have it with every judge who has a conflict with the institution.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["speaker_and_institution"]
    speaker_id: StrictPositiveInt64 = Field(examples=[42])
    institution_id: StrictPositiveInt64 = Field(examples=[7])

    @classmethod
    def from_schema(cls, between: db_schemas.SpeakerAndInstitution) -> Self:
        return cls(
            type="speaker_and_institution",
            speaker_id=between.speaker_id,
            institution_id=between.institution_id,
        )

    def to_schema(self) -> db_schemas.SpeakerAndInstitution:
        return db_schemas.SpeakerAndInstitution(
            speaker_id=self.speaker_id,
            institution_id=self.institution_id,
        )


@final
class JudgeAndJudge(BaseModel):
    """Each judge has the conflict with the other."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["judge_and_judge"]
    judge_ids: list[StrictPositiveInt64] = Field(
        description="The IDs of two different judges, in any order.",
        min_length=2,
        max_length=2,
        examples=[[42, 43]],
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_schema()
        return self

    @classmethod
    def from_schema(cls, between: db_schemas.JudgeAndJudge) -> Self:
        return cls(type="judge_and_judge", judge_ids=sorted(between.judge_ids))

    def to_schema(self) -> db_schemas.JudgeAndJudge:
        return db_schemas.JudgeAndJudge(frozenset(self.judge_ids))


type ConflictParties = Annotated[
    JudgeAndInstitution | JudgeAndSpeaker | SpeakerAndInstitution | JudgeAndJudge,
    Field(discriminator="type"),
]


def _parties_from_schema(between: db_schemas.ConflictParties) -> ConflictParties:
    match between:
        case db_schemas.JudgeAndInstitution():
            return JudgeAndInstitution.from_schema(between)
        case db_schemas.JudgeAndSpeaker():
            return JudgeAndSpeaker.from_schema(between)
        case db_schemas.SpeakerAndInstitution():
            return SpeakerAndInstitution.from_schema(between)
        case db_schemas.JudgeAndJudge():
            return JudgeAndJudge.from_schema(between)
        case _:  # pragma: no cover
            assert_never(between)


class RecordedConflictBase(BaseModel):
    kind_id: StrictPositiveInt64 = Field(
        description="The ID of the kind of conflict that it is.",
        examples=[3],
    )
    between: ConflictParties


@final
class RecordedConflictCreate(RecordedConflictBase):
    model_config = ConfigDict(extra="forbid")

    def to_schema(self) -> db_schemas.RecordedConflictCreate:
        return db_schemas.RecordedConflictCreate(
            kind_id=self.kind_id,
            between=self.between.to_schema(),
        )


@final
class RecordedConflict(RecordedConflictBase):
    id: int = Field(examples=[42])
    tournament_id: int = Field(examples=[1])

    @classmethod
    def from_schema(cls, conflict: db_schemas.RecordedConflict) -> Self:
        return cls(
            id=conflict.id,
            tournament_id=conflict.tournament_id,
            kind_id=conflict.kind_id,
            between=_parties_from_schema(conflict.between),
        )


@final
class ListRecordedConflictsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tournament_id: PositiveInt64
    judge_id: PositiveInt64 | None = Field(
        default=None,
        description="The ID of a judge who has the conflicts.",
    )
    speaker_id: PositiveInt64 | None = Field(
        default=None,
        description="The ID of a speaker who has the conflicts.",
    )
