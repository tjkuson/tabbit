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


class EligibleTeamBase(BaseModel):
    standing: TeamStanding


@final
class Contender(EligibleTeamBase):
    """An eligible team that can break in the category."""

    type: Literal["contender"] = "contender"


@final
class Excluded(EligibleTeamBase):
    """An eligible team that has been excluded from the category's break.

    It may also break in an earlier category.
    """

    type: Literal["excluded"] = "excluded"


@final
class BreaksEarlier(EligibleTeamBase):
    """An eligible team that breaks in an earlier category instead."""

    type: Literal["breaks_earlier"] = "breaks_earlier"
    break_category_id: int = Field(
        description="The ID of the earliest such category that the team breaks in.",
        examples=[42],
    )


type EligibleTeam = Annotated[
    Contender | Excluded | BreaksEarlier,
    Field(discriminator="type"),
]


def eligible_team_from_schema(eligible: db_schemas.EligibleTeam) -> EligibleTeam:
    standing = TeamStanding.from_domain(eligible.standing)
    match eligible.prospect:
        case breaks.Contender():
            return Contender(standing=standing)
        case breaks.Excluded():
            return Excluded(standing=standing)
        case breaks.BreaksEarlier():
            return BreaksEarlier(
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
        description="Whether these are still the best contenders, from the best.",
        examples=[True],
    )

    @classmethod
    def from_schema(cls, made: db_schemas.MadeBreak) -> Self:
        return cls(
            team_ids=[team.id for team in made.teams],
            follows_standings=made.follows_standings,
        )


@final
class DrawnCategory(BaseModel):
    type: Literal["drawn"] = "drawn"
    break_category_id: int = Field(examples=[42])
    debate_ids: list[int] = Field(
        description=(
            "The IDs of the category's debates in the round, in order of number."
        ),
        examples=[[13, 14]],
    )


@final
class ReadyCategory(BaseModel):
    type: Literal["ready"] = "ready"
    break_category_id: int = Field(examples=[42])
    team_ids: list[list[int]] = Field(
        description=(
            "The IDs of the teams of each of the category's debates in the round, "
            "in order of its number."
        ),
        examples=[[[1, 4, 5, 8], [2, 3, 6, 7]]],
    )
    advancing_per_debate: int = Field(
        description="How many teams advance from each debate. A final has one.",
        examples=[2],
    )


@final
class NotReadyCategory(BaseModel):
    type: Literal["not_ready"] = "not_ready"
    break_category_id: int = Field(examples=[42])
    reason: elimination.NotReadyToDraw = Field(
        examples=[elimination.NotReadyToDraw.BREAK_NOT_MADE],
    )


type CategoryInRound = Annotated[
    DrawnCategory | ReadyCategory | NotReadyCategory,
    Field(discriminator="type"),
]


def planned_category_from_schema(
    planned: db_schemas.PlannedCategory,
) -> ReadyCategory | NotReadyCategory:
    match planned.plan:
        case elimination.ReadyToDraw():
            return ReadyCategory(
                break_category_id=planned.category.id,
                team_ids=[list(team_ids) for team_ids in planned.plan.team_ids],
                advancing_per_debate=planned.plan.advancing_per_debate,
            )
        case elimination.NotReadyToDraw():
            return NotReadyCategory(
                break_category_id=planned.category.id,
                reason=planned.plan,
            )
        case _:  # pragma: no cover
            assert_never(planned.plan)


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
