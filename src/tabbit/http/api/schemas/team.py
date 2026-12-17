from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StrictBool

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class TeamBase(BaseModel):
    """Shared team properties."""

    name: NonBlankStr = Field(
        description="The full name of the team.",
        examples=["Edinburgh University Debates Union A"],
    )
    tournament_id: StrictPositiveInt64 = Field(
        description="The tournament ID.",
        examples=[42],
    )


@final
class TeamCreate(TeamBase):
    model_config = ConfigDict(extra="forbid")

    abbreviation: NonBlankStr | None = Field(
        default=None,
        description="The abbreviated name of the team.",
        examples=["EUDU A"],
    )


@final
class Team(TeamBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The team ID.",
        examples=[42],
    )
    abbreviation: str | None = Field(
        description="The abbreviated name of the team.",
        examples=["EUDU A"],
    )


@final
class TeamPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated full name of the team; not updated if unset.",
        examples=["Edinburgh University Debates Union A"],
    )
    abbreviation: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        description="The abbreviated name of the team; not updated if unset.",
        examples=["EUDU A"],
    )


@final
class ListTeamsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for team.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for a team.",
    )


@final
class TeamAvailability(BaseModel):
    """Whether a team can debate in a round."""

    team_id: int = Field(
        description="The team ID.",
        examples=[42],
    )
    is_available: bool = Field(
        description="Whether the team can debate in the round.",
    )


@final
class TeamAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: StrictBool = Field(
        description="Whether the team can debate in the round.",
    )
