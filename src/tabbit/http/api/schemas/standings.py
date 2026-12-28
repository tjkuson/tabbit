"""The standings of every format."""

from typing import Annotated
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas import standings as db_schemas
from tabbit.debating import british_parliamentary
from tabbit.debating import wsdc
from tabbit.http.api.schemas.british_parliamentary import (
    BritishParliamentarySpeakerStanding,
)
from tabbit.http.api.schemas.british_parliamentary import (
    BritishParliamentaryTeamStanding,
)
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.wsdc import WsdcSpeakerStanding
from tabbit.http.api.schemas.wsdc import WsdcTeamStanding

type TeamStanding = Annotated[
    BritishParliamentaryTeamStanding | WsdcTeamStanding,
    Field(discriminator="type"),
]


def team_standing_from_schema(standing: db_schemas.TeamStanding) -> TeamStanding:
    match standing:
        case british_parliamentary.TeamStanding():
            return BritishParliamentaryTeamStanding.from_domain(standing)
        case wsdc.TeamStanding():
            return WsdcTeamStanding.from_domain(standing)
        case _:  # pragma: no cover
            assert_never(standing)


type SpeakerStanding = Annotated[
    BritishParliamentarySpeakerStanding | WsdcSpeakerStanding,
    Field(discriminator="type"),
]


def speaker_standing_from_schema(
    standing: db_schemas.SpeakerStanding,
) -> SpeakerStanding:
    match standing:
        case british_parliamentary.SpeakerStanding():
            return BritishParliamentarySpeakerStanding.from_domain(standing)
        case wsdc.SpeakerStanding():
            return WsdcSpeakerStanding.from_domain(standing)
        case _:  # pragma: no cover
            assert_never(standing)


@final
class SpeakerStandingsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag_ids: frozenset[PositiveInt64] = Field(
        default=frozenset(),
        description="Rank only the speakers who have one of these tags.",
    )
