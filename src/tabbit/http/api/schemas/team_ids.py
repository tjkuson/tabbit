"""The teams in the positions of a debate, in the shape that the positions have."""

from typing import Annotated
from typing import assert_never
from typing import final

from pydantic import AfterValidator
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Discriminator
from pydantic import Field
from pydantic import Tag

from tabbit.debating import debates
from tabbit.debating.british_parliamentary import Position
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.wsdc import Side
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class BritishParliamentaryTeamIds(BaseModel):
    """The ID of the team in each position of a debate."""

    model_config = ConfigDict(extra="forbid")

    opening_government: StrictPositiveInt64 = Field(examples=[1])
    opening_opposition: StrictPositiveInt64 = Field(examples=[2])
    closing_government: StrictPositiveInt64 = Field(examples=[3])
    closing_opposition: StrictPositiveInt64 = Field(examples=[4])

    def to_domain(self) -> TeamPositions[Position]:
        return TeamPositions(
            Position,
            frozendict(
                {
                    Position.OPENING_GOVERNMENT: self.opening_government,
                    Position.OPENING_OPPOSITION: self.opening_opposition,
                    Position.CLOSING_GOVERNMENT: self.closing_government,
                    Position.CLOSING_OPPOSITION: self.closing_opposition,
                },
            ),
        )


@final
class WsdcTeamIds(BaseModel):
    """The ID of the team on each side of a debate."""

    model_config = ConfigDict(extra="forbid")

    proposition: StrictPositiveInt64 = Field(examples=[1])
    opposition: StrictPositiveInt64 = Field(examples=[2])

    def to_domain(self) -> TeamPositions[Side]:
        return TeamPositions(
            Side,
            frozendict(
                {
                    Side.PROPOSITION: self.proposition,
                    Side.OPPOSITION: self.opposition,
                },
            ),
        )


@final
class BracketTeamIds(BaseModel):
    """The ID of the team in each place in the bracket, until a toss decides the sides.

    The higher place is the better seed's, whoever has won it since.
    """

    model_config = ConfigDict(extra="forbid")

    higher_place: StrictPositiveInt64 = Field(examples=[1])
    lower_place: StrictPositiveInt64 = Field(examples=[2])

    def to_domain(self) -> TeamPositions[BracketPlace]:
        return TeamPositions(
            BracketPlace,
            frozendict(
                {
                    BracketPlace.HIGHER_PLACE: self.higher_place,
                    BracketPlace.LOWER_PLACE: self.lower_place,
                },
            ),
        )


def _find_shape(value: object) -> str | None:
    """Tell which positions a value is about from any one that it has."""
    match value:
        case (
            BritishParliamentaryTeamIds()
            | {"opening_government": _}
            | {"opening_opposition": _}
            | {"closing_government": _}
            | {"closing_opposition": _}
        ):
            return "british_parliamentary"
        case WsdcTeamIds() | {"proposition": _} | {"opposition": _}:
            return "wsdc"
        case BracketTeamIds() | {"higher_place": _} | {"lower_place": _}:
            return "bracket"
        case _:
            return None


def _check_debating_rules(team_ids: TeamIds) -> TeamIds:
    team_ids.to_domain()
    return team_ids


type TeamIds = Annotated[
    Annotated[BritishParliamentaryTeamIds, Tag("british_parliamentary")]
    | Annotated[WsdcTeamIds, Tag("wsdc")]
    | Annotated[BracketTeamIds, Tag("bracket")],
    Discriminator(
        _find_shape,
        custom_error_type="team_ids_without_positions",
        custom_error_message="Give the team in every position of the debate.",
    ),
    AfterValidator(_check_debating_rules),
]


def team_ids_from_domain(positions: debates.TeamPositions) -> TeamIds:
    kind = positions.kind
    by_name = {
        position.value: team_id for position, team_id in positions.team_ids.items()
    }
    if kind is Position:
        return BritishParliamentaryTeamIds(**by_name)
    if kind is Side:
        return WsdcTeamIds(**by_name)
    if kind is BracketPlace:
        return BracketTeamIds(**by_name)
    assert_never(kind)  # pragma: no cover
