from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.enums import RoundStatus
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class RoundBase(BaseModel):
    """Shared round properties."""

    name: NonBlankStr = Field(
        description="The full name of the round.",
        examples=["Round 1"],
    )
    abbreviation: NonBlankStr | None = Field(
        default=None,
        description="The abbreviated name of the round.",
        examples=["R1"],
    )
    tournament_id: StrictPositiveInt64 = Field(
        description="The tournament ID.",
        examples=[42],
    )
    sequence: StrictPositiveInt64 = Field(
        description=(
            "The sequence number of the round (determines order, starts from 1)."
        ),
        examples=[1],
    )
    status: RoundStatus = Field(
        description="The status of the round.",
        examples=[RoundStatus.DRAFT],
    )


class RoundID(BaseModel):
    id: int = Field(
        description="The round ID.",
        examples=[42],
    )


@final
class RoundCreate(RoundBase):
    model_config = ConfigDict(extra="forbid")


@final
class Round(RoundBase, RoundID):
    model_config = ConfigDict(from_attributes=True)


@final
class RoundPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated full name of the round; not updated if unset.",
        examples=["Round 1"],
    )
    abbreviation: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        description="The abbreviated name of the round; not updated if unset.",
        examples=["R1"],
    )
    sequence: StrictPositiveInt64 | MISSING = Field(
        default=MISSING,
        description="The updated sequence number; not updated if unset.",
        examples=[1],
    )
    status: RoundStatus | MISSING = Field(
        default=MISSING,
        description="The updated status; not updated if unset.",
        examples=[RoundStatus.DRAFT],
    )


@final
class ListRoundsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for round.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for a round.",
    )
    status: RoundStatus | None = Field(
        default=None,
        description="Optional status filter to search for rounds.",
    )
