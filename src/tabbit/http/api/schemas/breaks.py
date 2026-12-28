from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator

from tabbit.database.schemas import breaks as db_schemas
from tabbit.debating import breaks
from tabbit.debating import elimination
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.standings import TeamStanding
from tabbit.http.api.schemas.standings import team_standing_from_schema


class EligibleTeamBase(BaseModel):
    standing: TeamStanding


@final
class Contender(EligibleTeamBase):
    """An eligible team that can break in the category."""

    type: Literal["contender"]


@final
class Excluded(EligibleTeamBase):
    """An eligible team that has been excluded from the category's break.

    It may also break in an earlier category.
    """

    type: Literal["excluded"]


@final
class TooManySubstitutes(EligibleTeamBase):
    """An eligible team that cannot break, because of rule 7.1(c) of the WSDC.

    It has given more than one substitute speech in the preliminary rounds.
    """

    type: Literal["too_many_substitutes"]


@final
class Withdrew(EligibleTeamBase):
    """An eligible team that cannot break, as it withdrew from the tournament."""

    type: Literal["withdrew"]


@final
class BreaksEarlier(EligibleTeamBase):
    """An eligible team that breaks in an earlier category instead."""

    type: Literal["breaks_earlier"]
    break_category_id: int = Field(
        description="The ID of the earliest such category that the team breaks in.",
        examples=[42],
    )


type EligibleTeam = Annotated[
    Contender | Excluded | TooManySubstitutes | Withdrew | BreaksEarlier,
    Field(discriminator="type"),
]


def eligible_team_from_schema(eligible: db_schemas.EligibleTeam) -> EligibleTeam:
    standing = team_standing_from_schema(eligible.standing)
    match eligible.prospect:
        case breaks.Contender():
            return Contender(type="contender", standing=standing)
        case breaks.Excluded():
            return Excluded(type="excluded", standing=standing)
        case breaks.TooManySubstitutes():
            return TooManySubstitutes(type="too_many_substitutes", standing=standing)
        case breaks.Withdrew():
            return Withdrew(type="withdrew", standing=standing)
        case breaks.BreaksEarlier():
            return BreaksEarlier(
                type="breaks_earlier",
                standing=standing,
                break_category_id=eligible.prospect.category_id,
            )
        case _:  # pragma: no cover
            assert_never(eligible.prospect)


@final
class BreakingTeams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_ids: list[StrictPositiveInt64] = Field(
        description=(
            "The IDs of the teams that break, from the first seed. They are as many "
            "of the best contenders as the size of the category, and those that "
            "share a rank can be in any order."
        ),
        examples=[[3, 1, 4, 2]],
    )

    @field_validator("team_ids")
    @classmethod
    def check_for_repeats(cls, team_ids: list[int]) -> list[int]:
        if len(set(team_ids)) < len(team_ids):
            raise ValueError("A team can only break once.")
        return team_ids


@final
class Break(BaseModel):
    team_ids: list[int] = Field(
        description="The IDs of the teams that break, from the first seed.",
        examples=[[3, 1, 4, 2]],
    )
    follows_standings: bool = Field(
        description=(
            "Whether these are still the best contenders, from the best. Once a round "
            "of the category is drawn, the break stands even if they are not."
        ),
        examples=[True],
    )

    @classmethod
    def from_schema(cls, made: db_schemas.MadeBreak) -> Self:
        return cls(
            team_ids=[team.id for team in made.teams],
            follows_standings=made.follows_standings,
        )


@final
class NotReadyCategory(BaseModel):
    break_category_id: int = Field(examples=[42])
    reason: elimination.NotReadyToDraw = Field(
        examples=[elimination.NotReadyToDraw.BREAK_NOT_MADE],
    )


@final
class JudgeBreak(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_ids: list[StrictPositiveInt64] = Field(
        description=(
            "The IDs of the judges in the judge break. Once there are any, only "
            "they can judge an elimination round."
        ),
        examples=[[1, 2, 3]],
    )
