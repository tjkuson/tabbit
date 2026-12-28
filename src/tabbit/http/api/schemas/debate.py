from typing import Annotated
from typing import Literal
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.debate import NotInBreak
from tabbit.debating.judges import JudgeRole
from tabbit.debating.rounds import DebateStatus
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.team_ids import TeamIds
from tabbit.http.api.schemas.team_ids import team_ids_from_domain
from tabbit.http.api.schemas.team_result import TeamResult
from tabbit.http.api.schemas.team_result import team_results_from_domain


@final
class DebateJudge(BaseModel):
    judge_id: int = Field(examples=[42])
    role: JudgeRole = Field(examples=[JudgeRole.CHAIR])


class DebateBase(BaseModel):
    id: int = Field(examples=[42])
    round_id: int = Field(examples=[42])
    room_id: int = Field(examples=[42])
    team_ids: TeamIds = Field(
        description=(
            "The ID of the team in each position. If a toss decides the sides, the "
            "positions are the places that the teams have in the bracket until then."
        ),
    )
    judges: list[DebateJudge] = Field(
        description="Who is on the debate's panel, in order of judge ID."
    )
    status: DebateStatus = Field(
        description=(
            "What has become of the debate. One that has a result counts as held, even "
            "if that is a walkover. One is forfeited if a team has withdrawn from the "
            "tournament."
        ),
        examples=[DebateStatus.HELD],
    )
    team_results: list[TeamResult] = Field(
        description="How each team did, once the debate is held or forfeited.",
    )
    revision: int = Field(
        description=(
            "How many times the debate's teams, toss, or result have changed, or a team "
            "in it has withdrawn or been put back. Changing its teams, toss, or result "
            "takes the latest revision, so that nobody undoes a change that they have "
            "not seen."
        ),
        examples=[1],
    )


@final
class PreliminaryDebate(DebateBase):
    type: Literal["preliminary"]


@final
class EliminationDebate(DebateBase):
    type: Literal["elimination"]
    break_category_id: int = Field(examples=[42])
    number: int = Field(
        description=(
            "Which of the category's debates in the round this is, counting from 1. "
            "The best seed in the first round of a break is in the first."
        ),
        examples=[1],
    )
    advancing_count: int = Field(
        description="How many of the debate's teams advance. A final has one.",
        examples=[2],
    )


@final
class Toss(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_team_id: StrictPositiveInt64 = Field(
        description=(
            "The ID of the team on the side that speaks first, which in WSDC is the "
            "proposition."
        ),
        examples=[42],
    )
    revision: DebateRevision


type Debate = Annotated[
    PreliminaryDebate | EliminationDebate,
    Field(discriminator="type"),
]


def debate_from_details(details: DebateDetails) -> Debate:
    team_ids = team_ids_from_domain(details.debate.positions)
    judges = [
        DebateJudge(judge_id=judge_id, role=role)
        for judge_id, role in details.judge_roles.items()
    ]
    team_results = team_results_from_domain(details.debate)
    if details.break_debate is NotInBreak:
        return PreliminaryDebate(
            type="preliminary",
            id=details.id,
            round_id=details.round.id,
            room_id=details.room.id,
            team_ids=team_ids,
            judges=judges,
            status=details.status,
            team_results=team_results,
            revision=details.revision,
        )
    else:
        return EliminationDebate(
            type="elimination",
            id=details.id,
            round_id=details.round.id,
            room_id=details.room.id,
            team_ids=team_ids,
            judges=judges,
            status=details.status,
            team_results=team_results,
            revision=details.revision,
            break_category_id=details.break_debate.break_category_id,
            number=details.break_debate.number,
            advancing_count=details.break_debate.advancing_count,
        )


@final
class ListDebatesQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tournament_id: PositiveInt64
    round_id: PositiveInt64 | None = None
    break_category_id: PositiveInt64 | None = None
    team_id: PositiveInt64 | None = None
    judge_id: PositiveInt64 | None = None
