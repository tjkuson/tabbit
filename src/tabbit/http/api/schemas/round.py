from collections.abc import Mapping
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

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


@final
class DebateRooms(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_ids: Mapping[PositiveInt64, StrictPositiveInt64] = Field(
        description=(
            "The ID of the new room for each debate that moves, by debate ID. Two "
            "debates swap if each is given the other's room."
        ),
        examples=[{"42": 7, "43": 19}],
    )


@final
class ExpectedRooms(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_names: Mapping[PositiveInt64, NonBlankStr] = Field(
        description=(
            "The name of the room that the teams in each debate of the draw were told, "
            "by debate ID."
        ),
        examples=[{"42": "Room 3.204", "43": "Room 4.209"}],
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
