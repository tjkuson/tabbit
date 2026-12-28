import collections
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator

from tabbit.debating.debates import DebateId
from tabbit.debating.draw_edits import Edit
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import RoundKind
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.team_ids import TeamIds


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
    preparation_choice: PreparationChoice = Field(
        default=PreparationChoice.USUAL,
        description=(
            "Whether teams know the motion long before the round. The usual choice "
            "follows the rules of the format, and gives the round's `preparation`."
        ),
        examples=[PreparationChoice.USUAL],
    )
    smallest_panel: StrictPositiveInt64 | MISSING = Field(
        default=MISSING,
        description=(
            "The fewest judges with a vote that each debate in the round should have, "
            "though it can be held with fewer. Panels in WSDC are odd, so this has to "
            "be too. If it is left out, it is the same as in the round before. A first "
            "round has three for WSDC, as the rules of the format say, and one for "
            "British Parliamentary."
        ),
        examples=[3],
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
    preparation_choice: PreparationChoice = Field(examples=[PreparationChoice.USUAL])
    preparation: Preparation = Field(
        description=(
            "The preparation that the choice gives. In WSDC tournaments, the usual "
            "prepared rounds are the first two and any that is the final of every "
            "break category in it. The draw evens out each team's sides within each "
            "preparation."
        ),
        examples=[Preparation.IMPROMPTU],
    )
    smallest_panel: int = Field(
        description=(
            "The fewest judges with a vote that each debate in the round should have, "
            "though it can be held with fewer."
        ),
        examples=[3],
    )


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
    preparation_choice: PreparationChoice | MISSING = Field(
        default=MISSING,
        examples=[PreparationChoice.PREPARED],
    )
    smallest_panel: StrictPositiveInt64 | MISSING = Field(default=MISSING, examples=[5])


@final
class KeptBreak(BaseModel):
    """A break that stands, though it no longer has the best teams that can break."""

    model_config = ConfigDict(extra="forbid")

    break_category_id: StrictPositiveInt64 = Field(examples=[42])
    team_ids: list[StrictPositiveInt64] = Field(
        description="The IDs of the teams in it when you read it, from the first seed.",
        examples=[[1, 2]],
    )


@final
class DrawCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kept_breaks: list[KeptBreak] = Field(default_factory=list)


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

    def to_domain(self) -> dict[DebateId, int]:
        return {DebateId(move.debate_id): move.room_id for move in self.moves}


@final
class DebateEdit(BaseModel):
    """The teams that a debate should have."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(examples=[42])
    revision: DebateRevision
    team_ids: TeamIds


@final
class DrawEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    debates: list[DebateEdit] = Field(
        min_length=1,
        description=(
            "Every debate that should have other teams, or have them in other "
            "positions. If a team goes to another debate, give the one that it leaves "
            "as well. One that already has these teams in these positions does not "
            "change."
        ),
    )

    @field_validator("debates")
    @classmethod
    def check_for_repeats(
        cls,
        debates: list[DebateEdit],
    ) -> list[DebateEdit]:
        if len({debate.debate_id for debate in debates}) < len(debates):
            raise ValueError("Each debate can only be given once.")
        positions = collections.Counter(
            team_id
            for debate in debates
            for team_id in debate.team_ids.to_domain().team_ids.values()
        )
        if positions.total() > len(positions):
            raise ValueError("Each team can only have one position.")
        return debates

    def to_domain(self) -> dict[DebateId, Edit]:
        return {
            DebateId(debate.debate_id): Edit(
                positions=debate.team_ids.to_domain(),
                revision=debate.revision,
            )
            for debate in self.debates
        }
