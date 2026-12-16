from collections.abc import Mapping
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64


@final
class Debate(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The debate ID.",
        examples=[42],
    )
    round_id: PositiveInt64 = Field(
        description="The round ID.",
        examples=[42],
    )
    room_id: int = Field(
        description="The ID of the room that the debate is in.",
        examples=[42],
    )
    expected_room_name: str = Field(
        description=(
            "The name of the room that the teams expect: the one the debate was drawn "
            "in, or the one they have been told since."
        ),
        examples=["Room 3.204"],
    )
    team_ids: Mapping[DebatePosition, int] = Field(
        description="The ID of the team in each position.",
        examples=[
            {
                DebatePosition.OPENING_GOVERNMENT: 1,
                DebatePosition.OPENING_OPPOSITION: 2,
                DebatePosition.CLOSING_GOVERNMENT: 3,
                DebatePosition.CLOSING_OPPOSITION: 4,
            },
        ],
    )


@final
class ListDebatesQuery(Page):
    round_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional round ID filter to search for debates.",
    )
