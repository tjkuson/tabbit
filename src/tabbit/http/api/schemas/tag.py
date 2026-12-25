from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class TagBase(BaseModel):
    name: NonBlankStr = Field(
        examples=[
            "Novice",
            "English as a Second Language",
        ],
    )
    tournament_id: StrictPositiveInt64 = Field(examples=[42])


@final
class TagCreate(TagBase):
    model_config = ConfigDict(extra="forbid")


@final
class Tag(TagBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])


@final
class TagPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Expert"])


@final
class ListTagsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    tournament_id: PositiveInt64 | None = None
    speaker_id: PositiveInt64 | None = None
    judge_id: PositiveInt64 | None = None


@final
class AddSpeakersToTag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_ids: set[StrictPositiveInt64] = Field(examples=[[1, 2, 3]])


@final
class AddJudgesToTag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_ids: set[StrictPositiveInt64] = Field(examples=[[1, 2, 3]])
