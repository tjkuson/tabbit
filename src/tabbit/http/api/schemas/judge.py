from typing import Annotated
from typing import Self
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict

from tabbit.database.schemas import judge as db_schemas
from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.fields import NonBlankStr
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
    id: int = Field(examples=[42])
    current_score: int = Field(
        description=(
            "The judge's score after the last round that changed it, or else their "
            "base score."
        ),
        examples=[7],
    )

    @classmethod
    def from_schema(cls, judge: db_schemas.Judge, current_score: int) -> Self:
        return cls(
            id=judge.id,
            tournament_id=judge.tournament_id,
            institution_id=judge.institution_id,
            name=judge.name,
            highest_role=judge.highest_role,
            base_score=judge.base_score,
            current_score=current_score,
        )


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
