from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StrictBool
from pydantic import field_validator

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class RoomBase(BaseModel):
    name: NonBlankStr = Field(examples=["Room 3.204"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])


@final
class RoomCreate(RoomBase):
    model_config = ConfigDict(extra="forbid")


@final
class Room(RoomBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])


@final
class RoomPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Room 3.204"])


@final
class ListRoomsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    tournament_id: PositiveInt64 | None = None


@final
class RoomAvailability(BaseModel):
    room_id: int = Field(examples=[42])
    is_available: bool


@final
class RoomAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: StrictBool


@final
class RoomOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_ids: list[StrictPositiveInt64] = Field(
        description="The ID of every room in the tournament, in order of use.",
        examples=[[42, 7, 19]],
    )

    @field_validator("room_ids")
    @classmethod
    def check_for_repeats(cls, room_ids: list[int]) -> list[int]:
        if len(set(room_ids)) < len(room_ids):
            raise ValueError("Each room can only be in the order once.")
        return room_ids
