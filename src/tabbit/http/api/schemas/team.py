from typing import Self
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas import team as db_schemas
from tabbit.database.schemas.withdrawal import Withdrawal
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TeamKind
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class TeamBase(BaseModel):
    name: NonBlankStr = Field(examples=["Edinburgh University Debates Union A"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])


@final
class TeamCreate(TeamBase):
    model_config = ConfigDict(extra="forbid")

    abbreviation: NonBlankStr | None = Field(default=None, examples=["EUDU A"])
    kind: TeamKind = Field(
        default=TeamKind.COMPETING,
        description=(
            "Whether the team competes, or is a swing team that makes up the numbers. "
            "A swing team cannot break, and its speakers are not ranked."
        ),
        examples=[TeamKind.COMPETING],
    )
    seeding_group: SeedingGroup = Field(
        default=SeedingGroup.UNSEEDED,
        description=(
            "The quarter of the teams that the team was seeded in, from the "
            "strongest. A WSDC tournament goes by it in the first two rounds, or in "
            "every preliminary round if they are all drawn in advance."
        ),
        examples=[SeedingGroup.A],
    )


@final
class TeamWithdrawal(BaseModel):
    """A team that has left its tournament.

    It is in no draw from then on and cannot break. In a WSDC tournament, its debates
    that were already drawn are forfeits. By rule 6.4(d), the other team in one wins
    if it wins most of its other debates, and has as many ballots as it wins in them
    on average. If the tournament is drawn round by round, the debate counts as a
    walkover instead.
    """

    model_config = ConfigDict(extra="forbid")

    round_id: StrictPositiveInt64 = Field(
        description="The ID of the first preliminary round that the team misses.",
        examples=[42],
    )


@final
class Team(TeamBase):
    id: int = Field(examples=[42])
    abbreviation: str | None = Field(examples=["EUDU A"])
    kind: TeamKind = Field(
        description=(
            "Whether the team competes, or is a swing team that makes up the numbers. "
            "A swing team cannot break, and its speakers are not ranked."
        ),
        examples=[TeamKind.COMPETING],
    )
    seeding_group: SeedingGroup = Field(
        description=(
            "The quarter of the teams that the team was seeded in, from the "
            "strongest. A WSDC tournament goes by it in the first two rounds, or in "
            "every preliminary round if they are all drawn in advance."
        ),
        examples=[SeedingGroup.A],
    )
    withdrawal: TeamWithdrawal | None

    @classmethod
    def from_schema(cls, team: db_schemas.Team, withdrawal: Withdrawal | None) -> Self:
        return cls(
            id=team.id,
            tournament_id=team.tournament_id,
            name=team.name,
            abbreviation=team.abbreviation,
            kind=team.kind,
            seeding_group=team.seeding_group,
            withdrawal=(
                None
                if withdrawal is None
                else TeamWithdrawal(round_id=withdrawal.round_id)
            ),
        )


@final
class TeamPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        examples=["Edinburgh University Debates Union A"],
    )
    abbreviation: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        examples=["EUDU A"],
    )
    kind: TeamKind | MISSING = Field(default=MISSING, examples=[TeamKind.SWING])
    seeding_group: SeedingGroup | MISSING = Field(
        default=MISSING,
        examples=[SeedingGroup.B],
    )
