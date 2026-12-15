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
    """Shared tag properties."""

    name: NonBlankStr = Field(
        description="The name of the tag.",
        examples=[
            "Manchester Debating Union",
            "English as a Second Language",
        ],
    )
    tournament_id: StrictPositiveInt64 = Field(
        description="The tournament ID.",
        examples=[42],
    )


class TagID(BaseModel):
    id: int = Field(
        description="The tag ID.",
        examples=[42],
    )


@final
class TagCreate(TagBase):
    model_config = ConfigDict(extra="forbid")


@final
class Tag(TagBase, TagID):
    model_config = ConfigDict(from_attributes=True)


@final
class TagPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated name of the tag; not updated if unset.",
        examples=["Expert"],
    )


@final
class ListTagsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for tags.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for tags.",
    )
    speaker_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional speaker ID filter to search for tags.",
    )
    judge_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional judge ID filter to search for tags.",
    )


@final
class AddSpeakersToTag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_ids: set[StrictPositiveInt64] = Field(
        description="The IDs of the speakers to add to the tag.",
        examples=[[1, 2, 3]],
    )


@final
class AddJudgesToTag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_ids: set[StrictPositiveInt64] = Field(
        description="The IDs of the judges to add to the tag.",
        examples=[[1, 2, 3]],
    )
