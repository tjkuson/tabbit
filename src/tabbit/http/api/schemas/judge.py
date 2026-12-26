from typing import Annotated
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict
from pydantic import StrictBool

from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import Availability
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64

type JudgeScore = Annotated[
    int,
    Field(ge=min(JUDGE_SCORES), le=max(JUDGE_SCORES)),
]
type StrictJudgeScore = Annotated[JudgeScore, Strict()]


class JudgeBase(BaseModel):
    name: NonBlankStr = Field(examples=["Jane Smith"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])
    institution_id: StrictPositiveInt64 | None = Field(
        description="The ID of the institution that the judge is from.",
        examples=[42],
    )
    highest_role: JudgeRole = Field(
        description=(
            "The highest role that the judge should be given in a debate. A chair is "
            "higher than a panellist, who is higher than a trainee."
        ),
        examples=[JudgeRole.CHAIR],
    )
    base_score: StrictJudgeScore = Field(
        description="The score that the judge starts with. Higher is better.",
        examples=[8],
    )


@final
class JudgeCreate(JudgeBase):
    model_config = ConfigDict(extra="forbid")


@final
class Judge(JudgeBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])


@final
class JudgePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Jane Smith"])
    institution_id: StrictPositiveInt64 | MISSING | None = Field(
        default=MISSING,
        examples=[42],
    )
    highest_role: JudgeRole | MISSING = Field(
        default=MISSING,
        examples=[JudgeRole.CHAIR],
    )
    base_score: StrictJudgeScore | MISSING = Field(default=MISSING, examples=[8])


@final
class ListJudgesQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    tournament_id: PositiveInt64 | None = None


@final
class JudgeAvailability(BaseModel):
    judge_id: int = Field(examples=[42])
    availability: Availability = Field(examples=[Availability.AVAILABLE])
    score: int = Field(
        description=(
            "The judge's score in the round. It is their score after the latest "
            "earlier round that changed it, or else their base score."
        ),
        examples=[7],
    )


@final
class LatestScore(BaseModel):
    judge_id: int = Field(examples=[42])
    score: int = Field(
        description=(
            "The judge's score after the last round that changed it, or else their "
            "base score."
        ),
        examples=[7],
    )


@final
class ScoreAfterRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: StrictJudgeScore = Field(examples=[7])


@final
class ScoreChange(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    round_id: int = Field(
        description="The ID of the round after which the judge has the score.",
        examples=[3],
    )
    score: int = Field(examples=[7])


@final
class JudgeAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: StrictBool = Field(
        description=(
            "Whether the judge is to be available for the round. A judge who is "
            "not in the judge break still cannot judge an elimination round."
        ),
    )
