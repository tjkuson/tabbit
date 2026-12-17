from typing import Annotated
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict
from pydantic import StrictBool

from tabbit.debating.judges import ALLOWED_STRENGTHS
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64

type Strength = Annotated[
    int,
    Field(ge=min(ALLOWED_STRENGTHS), le=max(ALLOWED_STRENGTHS)),
]
type StrictStrength = Annotated[Strength, Strict()]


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
    institution_id: StrictPositiveInt64 | None = Field(
        description=(
            "The ID of the institution that the judge is from, or null if they are "
            "not from one."
        ),
        examples=[42],
    )
    highest_role: JudgeRole = Field(
        description=(
            "The highest role that the judge can have in a debate. A chair is "
            "higher than a panellist, who is higher than a trainee."
        ),
        examples=[JudgeRole.CHAIR],
    )
    strength: StrictStrength = Field(
        description="How good the judge is. A stronger judge has a higher number.",
        examples=[8],
    )


@final
class JudgeCreate(JudgeBase):
    model_config = ConfigDict(extra="forbid")


@final
class Judge(JudgeBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The judge ID.",
        examples=[42],
    )


@final
class JudgePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated full name of the judge; not updated if unset.",
        examples=["Jane Smith"],
    )
    institution_id: StrictPositiveInt64 | MISSING | None = Field(
        default=MISSING,
        description=(
            "The ID of the institution that the judge is from; not updated if unset."
        ),
        examples=[42],
    )
    highest_role: JudgeRole | MISSING = Field(
        default=MISSING,
        description="The highest role that the judge can have; not updated if unset.",
        examples=[JudgeRole.CHAIR],
    )
    strength: StrictStrength | MISSING = Field(
        default=MISSING,
        description="How good the judge is; not updated if unset.",
        examples=[8],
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


@final
class JudgeAvailability(BaseModel):
    """Whether a judge can judge in a round."""

    judge_id: int = Field(
        description="The judge ID.",
        examples=[42],
    )
    is_available: bool = Field(
        description="Whether the judge can judge in the round.",
    )


@final
class JudgeAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: StrictBool = Field(
        description="Whether the judge can judge in the round.",
    )
