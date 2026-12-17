from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class MotionBase(BaseModel):
    """Shared motion properties."""

    round_id: StrictPositiveInt64 = Field(
        description="The round ID.",
        examples=[42],
    )
    text: NonBlankStr = Field(
        description="The motion text.",
        examples=["This House would ban zoos."],
    )


@final
class MotionCreate(MotionBase):
    model_config = ConfigDict(extra="forbid")

    infoslide: NonBlankStr | None = Field(
        default=None,
        description="The infoslide providing additional context for the motion.",
        examples=["Zoos are facilities where animals are kept in captivity."],
    )


@final
class Motion(MotionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The motion ID.",
        examples=[42],
    )
    infoslide: str | None = Field(
        description="The infoslide providing additional context for the motion.",
        examples=["Zoos are facilities where animals are kept in captivity."],
    )


@final
class MotionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated motion text; not updated if unset.",
        examples=["This House would legalise all drugs."],
    )
    infoslide: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        description="The updated infoslide; not updated if unset.",
        examples=["Updated infoslide text."],
    )


@final
class ListMotionsQuery(Page):
    round_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional round ID filter to search for motions.",
    )
    text: str | None = Field(
        default=None,
        description="Optional text filter to search for motions.",
    )
