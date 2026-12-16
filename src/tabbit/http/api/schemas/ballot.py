from collections.abc import Mapping
from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StrictInt
from pydantic import model_validator

from tabbit.debating import british_parliamentary
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.http.api.schemas.fields import StrictNonNegativeInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class Speech(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: StrictPositiveInt64 = Field(
        description="The ID of the speaker who gave the speech.",
        examples=[42],
    )
    points: StrictInt = Field(
        description="The points given to the speech, from 50 to 100.",
        examples=[75],
    )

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


@final
class Ballot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: StrictNonNegativeInt64 = Field(
        description=(
            "How many times the debate's ballot has changed, counting the first one. "
            "To correct a ballot, send the revision that you read. To save the first "
            "one, send 0."
        ),
        examples=[0],
    )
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
    def from_domain(cls, ballot: british_parliamentary.Ballot, revision: int) -> Self:
        return cls(
            revision=revision,
            speeches={
                position: (Speech.from_domain(first), Speech.from_domain(second))
                for position, (first, second) in ballot.speeches.items()
            },
        )

    def to_domain(self) -> british_parliamentary.Ballot:
        return british_parliamentary.Ballot(
            speeches=frozendict(
                {
                    position: (first.to_domain(), second.to_domain())
                    for position, (first, second) in self.speeches.items()
                },
            ),
        )
