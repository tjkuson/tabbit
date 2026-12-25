from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import Field

from tabbit.debating import british_parliamentary


@final
class Standing(BaseModel):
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
    def from_domain(cls, standing: british_parliamentary.Standing) -> Self:
        return cls(
            rank=standing.rank,
            team_id=standing.team_id,
            team_points=standing.score.team_points,
            speaker_points=standing.score.speaker_points,
            firsts=standing.score.firsts,
            seconds=standing.score.seconds,
            draw_strength=standing.score.draw_strength,
        )
