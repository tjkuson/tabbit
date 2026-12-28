"""The results and standings of British Parliamentary tournaments."""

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

from tabbit.database.schemas.standings import DebateInRound
from tabbit.debating import british_parliamentary
from tabbit.debating.british_parliamentary import Position
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import StrictPositiveInt64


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
    speeches: Mapping[
        Position, tuple[BritishParliamentarySpeech, BritishParliamentarySpeech]
    ] = Field(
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
            speeches={
                position: (
                    BritishParliamentarySpeech.from_domain(first),
                    BritishParliamentarySpeech.from_domain(second),
                )
                for position, (first, second) in result.speeches.items()
            },
        )

    def to_domain(self) -> british_parliamentary.PreliminaryResult:
        return british_parliamentary.PreliminaryResult(
            speeches=frozendict(
                {
                    position: (first.to_domain(), second.to_domain())
                    for position, (first, second) in self.speeches.items()
                },
            ),
        )


@final
class BritishParliamentaryEliminationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["british_parliamentary_elimination"]
    revision: DebateRevision
    advancing: list[Position] = Field(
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


@final
class BritishParliamentaryTeamStanding(BaseModel):
    type: Literal["british_parliamentary"]
    rank: int = Field(
        description="The team's rank, which is shared by teams that are level.",
        examples=[1],
    )
    team_id: int = Field(examples=[42])
    team_points: int = Field(
        description=(
            "The team's total points. A team gets one point for each team that it "
            "beats in a debate."
        ),
        examples=[7],
    )
    speaker_points: int = Field(
        description="The total points given to the team's speeches.",
        examples=[456],
    )
    firsts: int = Field(
        description="The number of debates in which the team came first.",
        examples=[1],
    )
    seconds: int = Field(
        description="The number of debates in which the team came second.",
        examples=[2],
    )
    draw_strength: int = Field(
        description=(
            "The total team points of the teams that the team has met, where one "
            "that it met twice counts twice."
        ),
        examples=[30],
    )

    @classmethod
    def from_domain(cls, standing: british_parliamentary.TeamStanding) -> Self:
        return cls(
            type="british_parliamentary",
            rank=standing.rank,
            team_id=standing.team_id,
            team_points=standing.score.team_points,
            speaker_points=standing.score.speaker_points,
            firsts=standing.score.firsts,
            seconds=standing.score.seconds,
            draw_strength=standing.score.draw_strength,
        )


@final
class BritishParliamentaryCountedSpeech(BaseModel):
    round_id: int = Field(examples=[3])
    debate_id: int = Field(examples=[12])
    points: int = Field(examples=[79])


@final
class BritishParliamentarySpeakerStanding(BaseModel):
    type: Literal["british_parliamentary"]
    rank: int = Field(
        description="The speaker's rank, which is shared by speakers that are level.",
        examples=[1],
    )
    speaker_id: int = Field(examples=[42])
    total: int = Field(
        description="The total points of the speaker's counted speeches.",
        examples=[395],
    )
    speeches: list[BritishParliamentaryCountedSpeech] = Field(
        description=(
            "The speaker's best speech in each debate that they spoke in, in the "
            "order of the rounds."
        ),
    )

    @classmethod
    def from_domain(
        cls,
        standing: british_parliamentary.SpeakerStanding[DebateInRound],
    ) -> Self:
        speeches = [
            BritishParliamentaryCountedSpeech(
                round_id=debate.round_id,
                debate_id=debate.debate_id,
                points=points,
            )
            for debate, points in standing.score.points_by_debate.items()
        ]
        return cls(
            type="british_parliamentary",
            rank=standing.rank,
            speaker_id=standing.speaker_id,
            total=standing.score.total,
            speeches=speeches,
        )
