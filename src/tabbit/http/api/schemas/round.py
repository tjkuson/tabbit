from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator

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


@final
class RoundCreate(RoundBase):
    model_config = ConfigDict(extra="forbid")

    abbreviation: NonBlankStr | None = Field(
        default=None,
        description="The abbreviated name of the round.",
        examples=["R1"],
    )


@final
class Round(RoundBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The round ID.",
        examples=[42],
    )
    abbreviation: str | None = Field(
        description="The abbreviated name of the round.",
        examples=["R1"],
    )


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
class DebateMove(BaseModel):
    """A debate leaving its room for another."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(
        description="The debate ID.",
        examples=[42],
    )
    room_id: StrictPositiveInt64 = Field(
        description="The ID of the room that the debate moves to.",
        examples=[7],
    )


@final
class DebateMoves(BaseModel):
    model_config = ConfigDict(extra="forbid")

    moves: list[DebateMove] = Field(
        min_length=1,
        description=(
            "The move of each debate that moves. Two debates swap if each is given "
            "the other's room."
        ),
    )

    @field_validator("moves")
    @classmethod
    def check_for_repeats(cls, moves: list[DebateMove]) -> list[DebateMove]:
        if len({move.debate_id for move in moves}) < len(moves):
            raise ValueError("Each debate can only make one move.")
        return moves

    def to_domain(self) -> dict[int, int]:
        return {move.debate_id: move.room_id for move in self.moves}


@final
class AnnouncedRoom(BaseModel):
    """The room that has been announced for a debate."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(
        description="The debate ID.",
        examples=[42],
    )
    room_name: NonBlankStr = Field(
        description="The name of the room.",
        examples=["Room 3.204"],
    )


@final
class AnnouncedRooms(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rooms: list[AnnouncedRoom] = Field(
        min_length=1,
        description="The room that has been announced for each debate in the draw.",
    )

    @field_validator("rooms")
    @classmethod
    def check_for_repeats(cls, rooms: list[AnnouncedRoom]) -> list[AnnouncedRoom]:
        if len({room.debate_id for room in rooms}) < len(rooms):
            raise ValueError("Each debate can only have one announced room.")
        return rooms

    def to_domain(self) -> dict[int, str]:
        return {room.debate_id: room.room_name for room in self.rooms}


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
