from typing import Annotated
from typing import Literal
from typing import Self
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating import standings
from tabbit.debating.standings import NoForfeits
from tabbit.debating.standings import SpeakerMeasure
from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import Unranked
from tabbit.http.api.schemas.fields import PositiveInt64


@final
class TeamScore(BaseModel):
    measure: TeamMeasure = Field(
        description=(
            "What the format ranks teams by. `draw_strength` and `opponents_wins` are "
            "the team points or wins of every team that the team has met, where one "
            "that it met twice counts twice. `opponents_speaker_points` is the same for "
            "speaker points. `head_to_head` is how often the team beat the one that it "
            "is otherwise level with. `win_ratio` is the share of its debates that the "
            "team won."
        ),
        examples=[TeamMeasure.WINS],
    )
    value: float = Field(examples=[5])


@final
class TeamStanding(BaseModel):
    rank: int = Field(
        description="The team's rank, which is shared by teams that are level.",
        examples=[1],
    )
    team_id: int = Field(examples=[42])
    debate_count: int = Field(
        description="The number of preliminary debates that `scores` counts.",
        examples=[6],
    )
    scores: list[TeamScore] = Field(
        description="What the team is ranked by, in order of importance.",
    )
    pending_forfeits: int | MISSING = Field(
        default=MISSING,
        description=(
            "The number of debates that are not counted yet, as the team's opponent "
            "withdrew from the tournament. Only WSDC tournaments have this. By its rule "
            "6.4(d), the team's other preliminary debates decide these, so they count "
            "towards its wins and ballots once all of the others are decided."
        ),
        examples=[0],
    )

    @classmethod
    def from_domain(cls, standing: standings.TeamStanding) -> Self:
        record = standing.record
        return cls(
            rank=standing.rank,
            team_id=standing.team_id,
            debate_count=record.debate_count,
            scores=[
                TeamScore(measure=measure, value=float(value))
                for measure, value in record.measures.items()
            ],
            pending_forfeits=(
                MISSING
                if record.pending_forfeits is NoForfeits
                else record.pending_forfeits
            ),
        )


@final
class SpeakerMark(BaseModel):
    round_id: int = Field(examples=[3])
    debate_id: int = Field(examples=[12])
    mark: float = Field(
        description=(
            "What the judges gave the speech, on average. If the speaker gave two of "
            "this kind, it is the better one."
        ),
        examples=[76.5],
    )

    @classmethod
    def list_from_domain(cls, record: standings.SpeakerRecord) -> list[Self]:
        return [
            cls(round_id=debate.round_id, debate_id=debate.debate_id, mark=float(mark))
            for debate, mark in record.marks.items()
        ]


class SpeakerStandingBase(BaseModel):
    speaker_id: int = Field(examples=[42])
    ranked_by: SpeakerMeasure = Field(
        description="Which of `total` and `average` the format ranks speakers by.",
        examples=[SpeakerMeasure.AVERAGE],
    )
    total: float = Field(
        description="The total of the speaker's marks.",
        examples=[382.5],
    )
    average: float = Field(
        description="The average of the speaker's marks.",
        examples=[76.5],
    )
    marks: list[SpeakerMark] = Field(
        description=(
            "What the speaker got in each debate where they gave a speech that counts, "
            "in the order of the rounds."
        ),
    )


@final
class RankedSpeaker(SpeakerStandingBase):
    type: Literal["ranked"]
    rank: int = Field(
        description="The speaker's rank, which is shared by speakers that are level.",
        examples=[1],
    )


@final
class UnrankedSpeaker(SpeakerStandingBase):
    """A speaker who has missed too many rounds to be ranked."""

    type: Literal["unranked"]


type SpeakerStanding = Annotated[
    RankedSpeaker | UnrankedSpeaker,
    Field(discriminator="type"),
]


def speaker_standing_from_domain(
    standing: standings.SpeakerStanding,
) -> SpeakerStanding:
    record = standing.record
    if standing.rank is Unranked:
        return UnrankedSpeaker(
            type="unranked",
            speaker_id=standing.speaker_id,
            ranked_by=standing.ranked_by,
            total=float(record.total),
            average=float(record.average),
            marks=SpeakerMark.list_from_domain(record),
        )
    else:
        return RankedSpeaker(
            type="ranked",
            rank=standing.rank,
            speaker_id=standing.speaker_id,
            ranked_by=standing.ranked_by,
            total=float(record.total),
            average=float(record.average),
            marks=SpeakerMark.list_from_domain(record),
        )


@final
class SpeakerStandingsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag_ids: frozenset[PositiveInt64] = Field(
        default=frozenset(),
        description="Rank only the speakers who have one of these tags.",
    )
