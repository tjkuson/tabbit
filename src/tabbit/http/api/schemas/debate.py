from collections.abc import Mapping
from typing import Annotated
from typing import Literal
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import Field

from tabbit.database.schemas import debate as db_schemas
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64


class DebateBase(BaseModel):
    id: int = Field(examples=[42])
    round_id: int = Field(examples=[42])
    room_id: int = Field(examples=[42])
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
class PreliminaryDebate(DebateBase):
    type: Literal["preliminary"] = "preliminary"


@final
class EliminationDebate(DebateBase):
    type: Literal["elimination"] = "elimination"
    break_category_id: int = Field(examples=[42])
    number: int = Field(
        description=(
            "Which of the category's debates in the round this is, counting from 1. "
            "The best seed in the first round of a break is in the first."
        ),
        examples=[1],
    )
    advancing_count: int = Field(
        description="How many of the debate's teams advance. A final has one.",
        examples=[2],
    )


type Debate = Annotated[
    PreliminaryDebate | EliminationDebate,
    Field(discriminator="type"),
]


def debate_from_schema(debate: db_schemas.Debate) -> Debate:
    match debate:
        case db_schemas.PreliminaryDebate():
            return PreliminaryDebate(
                id=debate.id,
                round_id=debate.round_id,
                room_id=debate.room_id,
                team_ids=debate.team_ids,
            )
        case db_schemas.EliminationDebate():
            return EliminationDebate(
                id=debate.id,
                round_id=debate.round_id,
                room_id=debate.room_id,
                team_ids=debate.team_ids,
                break_category_id=debate.break_category_id,
                number=debate.number,
                advancing_count=debate.advancing_count,
            )
        case _:  # pragma: no cover
            assert_never(debate)


@final
class ListDebatesQuery(Page):
    round_id: PositiveInt64 | None = None
    break_category_id: PositiveInt64 | None = None
