from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StringConstraints

from tabbit.database.schemas import feedback as db_schemas
from tabbit.debating import feedback
from tabbit.debating.feedback import Expectation
from tabbit.debating.judges import JudgeId
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.judge import StrictJudgeScore

type Comments = Annotated[str, StringConstraints(strip_whitespace=True)]


@final
class TeamGiver(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["team"]
    team_id: StrictPositiveInt64 = Field(examples=[17])

    def to_domain(self) -> feedback.FromTeam:
        return feedback.FromTeam(self.team_id)


@final
class JudgeGiver(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["judge"]
    judge_id: StrictPositiveInt64 = Field(examples=[9])

    def to_domain(self) -> feedback.FromJudge:
        return feedback.FromJudge(JudgeId(self.judge_id))


type Giver = Annotated[TeamGiver | JudgeGiver, Field(discriminator="type")]


def giver_from_domain(giver: feedback.Giver) -> Giver:
    match giver:
        case feedback.FromTeam(team_id=team_id):
            return TeamGiver(type="team", team_id=team_id)
        case feedback.FromJudge(judge_id=judge_id):
            return JudgeGiver(type="judge", judge_id=judge_id)
        case _:  # pragma: no cover
            assert_never(giver)


class FeedbackBase(BaseModel):
    debate_id: StrictPositiveInt64 = Field(examples=[42])
    giver: Giver
    judge_id: StrictPositiveInt64 = Field(
        description="The ID of the judge whom the feedback is on.",
        examples=[8],
    )
    score: StrictJudgeScore = Field(examples=[7])


@final
class FeedbackCreate(FeedbackBase):
    model_config = ConfigDict(extra="forbid")

    comments: Comments = Field(default="", examples=["Weighed the closing half well."])

    def to_schema(self) -> db_schemas.FeedbackCreate:
        return db_schemas.FeedbackCreate(
            debate_id=self.debate_id,
            path=feedback.Path(self.giver.to_domain(), JudgeId(self.judge_id)),
            score=self.score,
            comments=self.comments,
        )


@final
class Feedback(FeedbackBase):
    id: int = Field(examples=[42])
    round_id: int = Field(examples=[3])
    is_taken: bool = Field(
        description=(
            "Whether the tournament takes this feedback, as the debate is now. It "
            "stops doing so if the judge or the giver is absent from the debate, for "
            "example."
        ),
    )
    comments: str = Field(examples=["Weighed the closing half well."])

    @classmethod
    def from_schema(cls, piece: db_schemas.Feedback) -> Self:
        return cls(
            id=piece.id,
            round_id=piece.round_id,
            debate_id=piece.debate_id,
            giver=giver_from_domain(piece.path.giver),
            judge_id=piece.path.judge_id,
            is_taken=piece.is_taken,
            score=piece.score,
            comments=piece.comments,
        )


@final
class FeedbackPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: StrictJudgeScore | MISSING = Field(default=MISSING, examples=[7])
    comments: Comments | MISSING = Field(
        default=MISSING,
        examples=["Weighed the closing half well."],
    )


@final
class ListFeedbackQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tournament_id: PositiveInt64
    round_id: PositiveInt64 | None = None
    debate_id: PositiveInt64 | None = None
    judge_id: PositiveInt64 | None = Field(
        default=None,
        description="The ID of the judge whom the feedback is on.",
    )
    from_team_id: PositiveInt64 | None = Field(
        default=None,
        description="The ID of a team that gave the feedback.",
    )
    from_judge_id: PositiveInt64 | None = Field(
        default=None,
        description="The ID of a judge who gave the feedback.",
    )


@final
class PossibleFeedback(BaseModel):
    giver: Giver
    judge_id: int = Field(
        description="The ID of the judge whom the feedback would be on.",
        examples=[8],
    )


@final
class MissingFromTeam(BaseModel):
    """Feedback that a team owes on a judge who delivered the adjudication."""

    type: Literal["team"]
    debate_id: int = Field(examples=[42])
    team_id: int = Field(examples=[17])


@final
class MissingFromJudge(BaseModel):
    type: Literal["judge"]
    debate_id: int = Field(examples=[42])
    giver_id: int = Field(
        description="The ID of the judge who owes the feedback.",
        examples=[9],
    )
    judge_id: int = Field(
        description="The ID of the judge whom the feedback is on.",
        examples=[8],
    )


type MissingFeedback = Annotated[
    MissingFromTeam | MissingFromJudge,
    Field(discriminator="type"),
]


def missing_feedback_from_schema(
    missing: db_schemas.MissingFeedback,
) -> MissingFeedback:
    match missing.owed:
        case feedback.OwedByTeam(team_id=team_id):
            return MissingFromTeam(
                type="team",
                debate_id=missing.debate_id,
                team_id=team_id,
            )
        case feedback.OwedByJudge(giver_id=giver_id, judge_id=judge_id):
            return MissingFromJudge(
                type="judge",
                debate_id=missing.debate_id,
                giver_id=giver_id,
                judge_id=judge_id,
            )
        case _:  # pragma: no cover
            assert_never(missing.owed)


@final
class FeedbackExpectations(BaseModel):
    """Who gives feedback on whom. Judges give it by their role and the other's."""

    model_config = ConfigDict(extra="forbid")

    from_teams: Expectation = Field(
        description=(
            "Feedback from a team on a judge who delivered the adjudication, who "
            "is the chair or a panellist."
        ),
        examples=[Expectation.EXPECTED],
    )
    chair_on_panellist: Expectation = Field(examples=[Expectation.EXPECTED])
    chair_on_trainee: Expectation = Field(examples=[Expectation.EXPECTED])
    panellist_on_chair: Expectation = Field(examples=[Expectation.EXPECTED])
    panellist_on_panellist: Expectation = Field(examples=[Expectation.NOT_TAKEN])
    panellist_on_trainee: Expectation = Field(examples=[Expectation.NOT_TAKEN])
    trainee_on_chair: Expectation = Field(examples=[Expectation.EXPECTED])
    trainee_on_panellist: Expectation = Field(examples=[Expectation.NOT_TAKEN])
    trainee_on_trainee: Expectation = Field(examples=[Expectation.NOT_TAKEN])

    @classmethod
    def from_domain(cls, expectations: feedback.FeedbackExpectations) -> Self:
        return cls(
            from_teams=expectations.from_teams,
            chair_on_panellist=expectations.chair_on_panellist,
            chair_on_trainee=expectations.chair_on_trainee,
            panellist_on_chair=expectations.panellist_on_chair,
            panellist_on_panellist=expectations.panellist_on_panellist,
            panellist_on_trainee=expectations.panellist_on_trainee,
            trainee_on_chair=expectations.trainee_on_chair,
            trainee_on_panellist=expectations.trainee_on_panellist,
            trainee_on_trainee=expectations.trainee_on_trainee,
        )

    def to_domain(self) -> feedback.FeedbackExpectations:
        return feedback.FeedbackExpectations(
            from_teams=self.from_teams,
            chair_on_panellist=self.chair_on_panellist,
            chair_on_trainee=self.chair_on_trainee,
            panellist_on_chair=self.panellist_on_chair,
            panellist_on_panellist=self.panellist_on_panellist,
            panellist_on_trainee=self.panellist_on_trainee,
            trainee_on_chair=self.trainee_on_chair,
            trainee_on_panellist=self.trainee_on_panellist,
            trainee_on_trainee=self.trainee_on_trainee,
        )
