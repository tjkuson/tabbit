from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas import standings as db_schemas
from tabbit.debating import british_parliamentary
from tabbit.http.api.schemas.fields import PositiveInt64


@final
class TeamStanding(BaseModel):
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
            rank=standing.rank,
            team_id=standing.team_id,
            team_points=standing.score.team_points,
            speaker_points=standing.score.speaker_points,
            firsts=standing.score.firsts,
            seconds=standing.score.seconds,
            draw_strength=standing.score.draw_strength,
        )


@final
class CountedSpeech(BaseModel):
    round_id: int = Field(examples=[3])
    debate_id: int = Field(examples=[12])
    points: int = Field(examples=[79])


@final
class SpeakerStanding(BaseModel):
    rank: int = Field(
        description="The speaker's rank, which is shared by speakers that are level.",
        examples=[1],
    )
    speaker_id: int = Field(examples=[42])
    total: int = Field(
        description="The total points of the speaker's counted speeches.",
        examples=[395],
    )
    speeches: list[CountedSpeech] = Field(
        description=(
            "The speaker's best speech in each debate that they spoke in, in the "
            "order of the rounds."
        ),
    )

    @classmethod
    def from_domain(
        cls,
        standing: british_parliamentary.SpeakerStanding[db_schemas.DebateInRound],
    ) -> Self:
        speeches = [
            CountedSpeech(
                round_id=debate.round_id,
                debate_id=debate.debate_id,
                points=points,
            )
            for debate, points in standing.score.points_by_debate.items()
        ]
        return cls(
            rank=standing.rank,
            speaker_id=standing.speaker_id,
            total=standing.score.total,
            speeches=speeches,
        )


@final
class SpeakerStandingsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag_ids: frozenset[PositiveInt64] = Field(
        default=frozenset(),
        description="Rank only the speakers who have one of these tags.",
    )
