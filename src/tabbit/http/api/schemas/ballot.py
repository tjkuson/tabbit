from collections.abc import Mapping
from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StrictInt
from pydantic import field_validator
from pydantic import model_validator

from tabbit.debating import british_parliamentary
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.http.api.schemas.fields import StrictNonNegativeInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class Speech(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: StrictPositiveInt64 = Field(examples=[42])
    points: StrictInt = Field(examples=[75])

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        """Build the domain object, which raises an error if a rule is broken."""
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, speech: british_parliamentary.Speech) -> Self:
        return cls(speaker_id=speech.speaker_id, points=speech.points)

    def to_domain(self) -> british_parliamentary.Speech:
        return british_parliamentary.Speech(
            speaker_id=self.speaker_id,
            points=self.points,
        )


class BallotBase(BaseModel):
    revision: StrictNonNegativeInt64 = Field(
        description=(
            "How many times the debate's ballot has changed, counting the first one. "
            "To correct a ballot, send the revision that you read. To save the first "
            "one, send 0."
        ),
        examples=[0],
    )


@final
class PreliminaryBallot(BallotBase):
    model_config = ConfigDict(extra="forbid")

    type: Literal["preliminary"]
    speeches: Mapping[DebatePosition, tuple[Speech, Speech]] = Field(
        description=(
            "Two speeches from each of the four teams, in speaking order. "
            "No two teams can have the same total points."
        ),
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        """Build the domain object, which raises an error if a rule is broken."""
        self.to_domain()
        return self

    @classmethod
    def from_domain(
        cls,
        ballot: british_parliamentary.PreliminaryBallot,
        revision: int,
    ) -> Self:
        return cls(
            type="preliminary",
            revision=revision,
            speeches={
                position: (Speech.from_domain(first), Speech.from_domain(second))
                for position, (first, second) in ballot.speeches.items()
            },
        )

    def to_domain(self) -> british_parliamentary.PreliminaryBallot:
        return british_parliamentary.PreliminaryBallot(
            speeches=frozendict(
                {
                    position: (first.to_domain(), second.to_domain())
                    for position, (first, second) in self.speeches.items()
                },
            ),
        )


@final
class EliminationBallot(BallotBase):
    model_config = ConfigDict(extra="forbid")

    type: Literal["elimination"]
    advancing: list[DebatePosition] = Field(
        description=(
            "The positions of the teams that advance. A final has one, its winner, "
            "and any other debate has two."
        ),
        examples=[
            [DebatePosition.OPENING_GOVERNMENT, DebatePosition.CLOSING_OPPOSITION],
        ],
    )

    @field_validator("advancing")
    @classmethod
    def check_for_repeats(cls, advancing: list[DebatePosition]) -> list[DebatePosition]:
        if len(set(advancing)) < len(advancing):
            raise ValueError("A team can only advance once.")
        return advancing

    @classmethod
    def from_domain(
        cls,
        ballot: british_parliamentary.EliminationBallot,
        revision: int,
    ) -> Self:
        return cls(
            type="elimination",
            revision=revision,
            advancing=[
                position for position in DebatePosition if position in ballot.advancing
            ],
        )

    def to_domain(self) -> british_parliamentary.EliminationBallot:
        return british_parliamentary.EliminationBallot(frozenset(self.advancing))


type Ballot = Annotated[
    PreliminaryBallot | EliminationBallot,
    Field(discriminator="type"),
]


def ballot_from_domain(ballot: british_parliamentary.Ballot, revision: int) -> Ballot:
    match ballot:
        case british_parliamentary.PreliminaryBallot():
            return PreliminaryBallot.from_domain(ballot, revision)
        case british_parliamentary.EliminationBallot():
            return EliminationBallot.from_domain(ballot, revision)
        case _:  # pragma: no cover
            assert_never(ballot)
