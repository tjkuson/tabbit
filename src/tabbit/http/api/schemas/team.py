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
    name: NonBlankStr = Field(examples=["Edinburgh University Debates Union A"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])


@final
class TeamCreate(TeamBase):
    model_config = ConfigDict(extra="forbid")

    abbreviation: NonBlankStr | None = Field(default=None, examples=["EUDU A"])


@final
class Team(TeamBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])
    abbreviation: str | None = Field(examples=["EUDU A"])


@final
class TeamPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        examples=["Edinburgh University Debates Union A"],
    )
    abbreviation: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        examples=["EUDU A"],
    )


@final
class ListTeamsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    tournament_id: PositiveInt64 | None = None


@final
class TeamAvailability(BaseModel):
    team_id: int = Field(examples=[42])
    is_available: bool


@final
class TeamAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: StrictBool
