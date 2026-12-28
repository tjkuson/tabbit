"""The positions of a debate in each format, and the teams in them.

The API description needs a different name for the sides of each format.
"""

from collections.abc import Mapping
from operator import itemgetter
from typing import Annotated
from typing import assert_never
from typing import final

from pydantic import AfterValidator
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Discriminator
from pydantic import Field
from pydantic import Tag

from tabbit.debating import formats
from tabbit.debating import positions
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.http.api.schemas.fields import StrictPositiveInt64

type BritishParliamentaryPosition = british_parliamentary.Position

type WsdcSide = wsdc.Side

type AustralsSide = australs.Side

type AnyPosition = BritishParliamentaryPosition | WsdcSide | AustralsSide | BracketPlace


@final
class BritishParliamentaryTeamIds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opening_government: StrictPositiveInt64 = Field(examples=[1])
    opening_opposition: StrictPositiveInt64 = Field(examples=[2])
    closing_government: StrictPositiveInt64 = Field(examples=[3])
    closing_opposition: StrictPositiveInt64 = Field(examples=[4])

    def to_domain(self) -> TeamPositions[british_parliamentary.Position]:
        in_order = [
            self.opening_government,
            self.opening_opposition,
            self.closing_government,
            self.closing_opposition,
        ]
        return TeamPositions.in_order(british_parliamentary.Position, in_order)


@final
class WsdcTeamIds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposition: StrictPositiveInt64 = Field(examples=[1])
    opposition: StrictPositiveInt64 = Field(examples=[2])

    def to_domain(self) -> TeamPositions[wsdc.Side]:
        return TeamPositions.in_order(wsdc.Side, [self.proposition, self.opposition])


@final
class AustralsTeamIds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    affirmative: StrictPositiveInt64 = Field(examples=[1])
    negative: StrictPositiveInt64 = Field(examples=[2])

    def to_domain(self) -> TeamPositions[australs.Side]:
        return TeamPositions.in_order(australs.Side, [self.affirmative, self.negative])


@final
class BracketTeamIds(BaseModel):
    """The teams of a debate whose sides a toss has yet to decide."""

    model_config = ConfigDict(extra="forbid")

    higher_place: StrictPositiveInt64 = Field(examples=[1])
    lower_place: StrictPositiveInt64 = Field(examples=[2])

    def to_domain(self) -> TeamPositions[BracketPlace]:
        return TeamPositions.in_order(
            BracketPlace,
            [self.higher_place, self.lower_place],
        )


def _find_kind(team_ids: object) -> str | None:
    """Say which kind of positions differs least from those that teams have.

    If one is missing or misspelt, the error can then name it.
    """
    kinds = {
        "british_parliamentary": BritishParliamentaryTeamIds,
        "wsdc": WsdcTeamIds,
        "australs": AustralsTeamIds,
        "bracket": BracketTeamIds,
    }
    differences = {}
    for name, kind in kinds.items():
        if isinstance(team_ids, kind):
            return name
        in_kind = kind.model_fields.keys()
        if isinstance(team_ids, Mapping) and len(team_ids.keys() & in_kind) > 0:
            differences[name] = len(team_ids.keys() ^ in_kind)
    closest, _ = min(differences.items(), key=itemgetter(1), default=(None, 0))
    return closest


def _check_debating_rules[
    Teams: (
        BritishParliamentaryTeamIds,
        WsdcTeamIds,
        AustralsTeamIds,
        BracketTeamIds,
    )
](team_ids: Teams) -> Teams:
    team_ids.to_domain()
    return team_ids


type TeamIds = Annotated[
    Annotated[BritishParliamentaryTeamIds, Tag("british_parliamentary")]
    | Annotated[WsdcTeamIds, Tag("wsdc")]
    | Annotated[AustralsTeamIds, Tag("australs")]
    | Annotated[BracketTeamIds, Tag("bracket")],
    Discriminator(
        _find_kind,
        custom_error_type="positions_unknown",
        custom_error_message="Give a team for each position of the debate",
    ),
    AfterValidator(_check_debating_rules),
]


def team_ids_from_domain(in_debate: formats.TeamPositions) -> TeamIds:
    team_ids = {
        position.value: team_id for position, team_id in in_debate.team_ids.items()
    }
    match in_debate.kind:
        case british_parliamentary.Position:
            return BritishParliamentaryTeamIds.model_validate(team_ids)
        case wsdc.Side:
            return WsdcTeamIds.model_validate(team_ids)
        case australs.Side:
            return AustralsTeamIds.model_validate(team_ids)
        case positions.BracketPlace:
            return BracketTeamIds.model_validate(team_ids)
        case _:  # pragma: no cover
            assert_never(in_debate.kind)
