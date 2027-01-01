"""The results of British Parliamentary debates."""

from collections.abc import Mapping
from typing import Literal
from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StrictInt
from pydantic import field_validator
from pydantic import model_validator

from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats.british_parliamentary import Position
from tabbit.debating.positions import ByPosition
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.positions import BritishParliamentaryPosition


@final
class BritishParliamentarySpeech(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: StrictPositiveInt64 = Field(examples=[42])
    points: StrictInt = Field(
        ge=british_parliamentary.Speech.allowed_points[0],
        le=british_parliamentary.Speech.allowed_points[-1],
        examples=[75],
    )

    @classmethod
    def from_domain(cls, speech: british_parliamentary.Speech) -> Self:
        return cls(speaker_id=speech.speaker_id, points=speech.points)

    def to_domain(self) -> british_parliamentary.Speech:
        return british_parliamentary.Speech(
            speaker_id=self.speaker_id,
            points=self.points,
        )


@final
class BritishParliamentaryPreliminaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["british_parliamentary_preliminary"]
    revision: DebateRevision
    ranking: list[BritishParliamentaryPosition] = Field(
        description=(
            "The positions of the teams from first place to last, as the judges have "
            "written them down. They have to be in the order of the teams' total "
            "points, or there is a mistake in the ballot."
        ),
        examples=[
            [
                Position.CLOSING_OPPOSITION,
                Position.OPENING_GOVERNMENT,
                Position.CLOSING_GOVERNMENT,
                Position.OPENING_OPPOSITION,
            ],
        ],
    )
    speeches: Mapping[
        BritishParliamentaryPosition,
        tuple[BritishParliamentarySpeech, BritishParliamentarySpeech],
    ] = Field(
        min_length=len(british_parliamentary.Position),
        description=(
            "Two speeches from each of the four teams, in speaking order. "
            "No two teams can have the same total points."
        ),
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(
        cls,
        result: british_parliamentary.PreliminaryResult,
        revision: int,
    ) -> Self:
        return cls(
            type="british_parliamentary_preliminary",
            revision=revision,
            ranking=result.ranking,
            speeches={
                position: (
                    BritishParliamentarySpeech.from_domain(first),
                    BritishParliamentarySpeech.from_domain(second),
                )
                for position, (first, second) in result.speeches.values.items()
            },
        )

    def to_domain(self) -> british_parliamentary.PreliminaryResult:
        return british_parliamentary.PreliminaryResult.handed_in(
            ranking=self.ranking,
            speeches=ByPosition(
                Position,
                frozendict(
                    {
                        position: (first.to_domain(), second.to_domain())
                        for position, (first, second) in self.speeches.items()
                    },
                ),
            ),
        )


@final
class BritishParliamentaryEliminationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["british_parliamentary_elimination"]
    revision: DebateRevision
    advancing: list[BritishParliamentaryPosition] = Field(
        description=(
            "The positions of the teams that advance. A final has one, its winner, "
            "and any other debate has two."
        ),
        examples=[
            [Position.OPENING_GOVERNMENT, Position.CLOSING_OPPOSITION],
        ],
    )

    @field_validator("advancing")
    @classmethod
    def check_for_repeats(cls, advancing: list[Position]) -> list[Position]:
        if len(set(advancing)) < len(advancing):
            raise ValueError("A team can only advance once.")
        return advancing

    @classmethod
    def from_domain(
        cls,
        result: british_parliamentary.EliminationResult,
        revision: int,
    ) -> Self:
        return cls(
            type="british_parliamentary_elimination",
            revision=revision,
            advancing=[
                position for position in Position if position in result.advancing
            ],
        )

    def to_domain(self) -> british_parliamentary.EliminationResult:
        return british_parliamentary.EliminationResult(frozenset(self.advancing))


@final
class BritishParliamentaryPreliminaryTeamResult(BaseModel):
    type: Literal["british_parliamentary_preliminary"]
    team_id: int = Field(examples=[42])
    rank: int = Field(description="From 1 for the best to 4.", examples=[1])
    team_points: int = Field(
        description="One for each team that the team beat.",
        examples=[3],
    )
    speaker_points: int = Field(examples=[156])

    @classmethod
    def from_domain(
        cls,
        team_id: int,
        result: british_parliamentary.TeamResult,
    ) -> Self:
        return cls(
            type="british_parliamentary_preliminary",
            team_id=team_id,
            rank=result.rank,
            team_points=result.team_points,
            speaker_points=result.speaker_points,
        )


@final
class BritishParliamentaryEliminationTeamResult(BaseModel):
    type: Literal["british_parliamentary_elimination"]
    team_id: int = Field(examples=[42])
    is_advancing: bool = Field(description="In a final, whether the team won.")
