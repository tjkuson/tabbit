from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class JudgeBase(BaseModel):
    """Shared judge properties."""

    name: NonBlankStr = Field(
        description="The full name of the judge.",
        examples=["Jane Smith"],
    )
    tournament_id: StrictPositiveInt64 = Field(
        description="The tournament ID.",
        examples=[42],
    )


class JudgeID(BaseModel):
    id: int = Field(
        description="The judge ID.",
        examples=[42],
    )


@final
class JudgeCreate(JudgeBase):
    model_config = ConfigDict(extra="forbid")


@final
class Judge(JudgeBase, JudgeID):
    model_config = ConfigDict(from_attributes=True)


@final
class JudgePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated full name of the judge; not updated if unset.",
        examples=["Jane Smith"],
    )


@final
class ListJudgesQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for judge.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for a judge.",
    )
