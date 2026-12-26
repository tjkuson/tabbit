from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator

from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import RoundKind
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class RoundBase(BaseModel):
    name: NonBlankStr = Field(examples=["Round 1"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])
    sequence: StrictPositiveInt64 = Field(
        description=(
            "The round's number among the tournament's rounds of its kind, from 1. "
            "Rounds of a kind are held in this order, and every preliminary round "
            "comes before the first elimination round."
        ),
        examples=[1],
    )


@final
class RoundCreate(RoundBase):
    model_config = ConfigDict(extra="forbid")

    abbreviation: NonBlankStr | None = Field(default=None, examples=["R1"])
    kind: RoundKind = Field(
        default=RoundKind.PRELIMINARY,
        examples=[RoundKind.PRELIMINARY],
    )
    adjudication: Adjudication = Field(
        default=Adjudication.OPEN,
        examples=[Adjudication.OPEN],
    )


@final
class Round(RoundBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])
    abbreviation: str | None = Field(examples=["R1"])
    kind: RoundKind = Field(
        examples=[RoundKind.PRELIMINARY],
    )
    adjudication: Adjudication = Field(examples=[Adjudication.OPEN])


@final
class RoundPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Round 1"])
    abbreviation: NonBlankStr | MISSING | None = Field(default=MISSING, examples=["R1"])
    sequence: StrictPositiveInt64 | MISSING = Field(default=MISSING, examples=[1])
    adjudication: Adjudication | MISSING = Field(
        default=MISSING,
        examples=[Adjudication.CLOSED],
    )


@final
class DebateMove(BaseModel):
    """A debate leaving its room for another."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(examples=[42])
    room_id: StrictPositiveInt64 = Field(examples=[7])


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
class ListRoundsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    tournament_id: PositiveInt64 | None = None
