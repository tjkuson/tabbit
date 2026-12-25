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
    round_id: StrictPositiveInt64 = Field(examples=[42])
    text: NonBlankStr = Field(examples=["This House would ban zoos."])


@final
class MotionCreate(MotionBase):
    model_config = ConfigDict(extra="forbid")

    infoslide: NonBlankStr | None = Field(
        default=None,
        examples=["Zoos are facilities where animals are kept in captivity."],
    )


@final
class Motion(MotionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])
    infoslide: str | None = Field(
        examples=["Zoos are facilities where animals are kept in captivity."],
    )


@final
class MotionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: NonBlankStr | MISSING = Field(
        default=MISSING,
        examples=["This House would legalise all drugs."],
    )
    infoslide: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        examples=["Updated infoslide text."],
    )


@final
class ListMotionsQuery(Page):
    round_id: PositiveInt64 | None = None
    text: str | None = Field(
        default=None,
        description="Only motions that contain this text, ignoring case.",
    )
