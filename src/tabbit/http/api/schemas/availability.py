from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StrictBool
from pydantic import model_validator

from tabbit.database.schemas import judge as judge_schemas
from tabbit.database.schemas import room as room_schemas
from tabbit.database.schemas import round as round_schemas
from tabbit.database.schemas import team as team_schemas
from tabbit.debating.judges import Availability
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class TeamAvailability(BaseModel):
    team_id: int = Field(examples=[42])
    is_available: bool
    has_withdrawn: bool = Field(
        description="Whether the team withdrew from the tournament before the round.",
    )

    @classmethod
    def from_schema(cls, entry: team_schemas.TeamAvailability) -> Self:
        return cls(
            team_id=entry.team.id,
            is_available=entry.is_available,
            has_withdrawn=entry.has_withdrawn,
        )


@final
class JudgeAvailability(BaseModel):
    judge_id: int = Field(examples=[42])
    availability: Availability = Field(examples=[Availability.AVAILABLE])

    @classmethod
    def from_schema(cls, entry: judge_schemas.JudgeAvailability) -> Self:
        return cls(judge_id=entry.judge.id, availability=entry.availability)


@final
class RoomAvailability(BaseModel):
    room_id: int = Field(examples=[42])
    is_available: bool

    @classmethod
    def from_schema(cls, entry: room_schemas.RoomAvailability) -> Self:
        return cls(room_id=entry.room.id, is_available=entry.is_available)


@final
class RoundAvailability(BaseModel):
    teams: list[TeamAvailability] = Field(
        description=(
            "Every team in the tournament, in order of name. Once a round is drawn, "
            "the available teams are those in its debates. Until then, no team is "
            "available for an elimination round. A team that has withdrawn never is."
        ),
    )
    judges: list[JudgeAvailability] = Field(
        description="Every judge in the tournament, in order of name.",
    )
    rooms: list[RoomAvailability] = Field(
        description="Every room in the tournament, in order of use.",
    )


@final
class TeamAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: StrictPositiveInt64 = Field(examples=[42])
    is_available: StrictBool


@final
class JudgeAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(examples=[42])
    is_available: StrictBool = Field(
        description=(
            "Whether the judge is to be available for the round. A judge who is "
            "not in the judge break still cannot judge an elimination round."
        ),
    )


@final
class RoomAvailabilityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: StrictPositiveInt64 = Field(examples=[42])
    is_available: StrictBool


@final
class RoundAvailabilityPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teams: list[TeamAvailabilityChange] = Field(
        default=[],
        description="The teams that change, which they can until the round is drawn.",
    )
    judges: list[JudgeAvailabilityChange] = Field(
        default=[],
        description="The judges who change.",
    )
    rooms: list[RoomAvailabilityChange] = Field(
        default=[],
        description=(
            "The rooms that change. If the round is drawn, a debate that has no "
            "result leaves a room that is no longer available."
        ),
    )

    @model_validator(mode="after")
    def check_for_repeats(self) -> Self:
        changes = self.to_schema()
        if (
            len(changes.teams) < len(self.teams)
            or len(changes.judges) < len(self.judges)
            or len(changes.rooms) < len(self.rooms)
        ):
            raise ValueError("Each team, judge, and room can only change once.")
        return self

    def to_schema(self) -> round_schemas.AvailabilityChanges:
        return round_schemas.AvailabilityChanges(
            teams={change.team_id: change.is_available for change in self.teams},
            judges={change.judge_id: change.is_available for change in self.judges},
            rooms={change.room_id: change.is_available for change in self.rooms},
        )
