from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StringConstraints

from tabbit.database.schemas import feedback as db_schemas
from tabbit.debating import feedback
from tabbit.debating.feedback import Expectation
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.judge import StrictJudgeScore

type Comments = Annotated[str, StringConstraints(strip_whitespace=True)]


@final
class FeedbackContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: StrictJudgeScore = Field(examples=[7])
    comments: Comments = Field(default="", examples=["Weighed the closing half well."])

    def to_schema(self) -> db_schemas.FeedbackContent:
        return db_schemas.FeedbackContent(score=self.score, comments=self.comments)


@final
class FeedbackFromTeam(BaseModel):
    debate_id: int = Field(examples=[42])
    round_id: int = Field(examples=[3])
    team_id: int = Field(examples=[17])
    judge_id: int = Field(
        description="The ID of the judge whom the feedback is on.",
        examples=[8],
    )
    judge_role: JudgeRole = Field(examples=[JudgeRole.CHAIR])
    is_taken: bool = Field(
        description=(
            "Whether the tournament takes this feedback as the debate is now. "
            "Feedback that is not taken is left out of the judge's feedback scores."
        ),
    )
    score: int = Field(examples=[7])
    comments: str = Field(examples=["Weighed the closing half well."])

    @classmethod
    def from_schema(cls, piece: db_schemas.FeedbackFromTeam) -> Self:
        return cls(
            debate_id=piece.debate_id,
            round_id=piece.round_id,
            team_id=piece.team_id,
            judge_id=piece.judge_id,
            judge_role=piece.judge_role,
            is_taken=piece.is_taken,
            score=piece.score,
            comments=piece.comments,
        )


@final
class FeedbackFromJudge(BaseModel):
    debate_id: int = Field(examples=[42])
    round_id: int = Field(examples=[3])
    giver_id: int = Field(
        description="The ID of the judge who gave the feedback.",
        examples=[9],
    )
    giver_role: JudgeRole = Field(examples=[JudgeRole.PANELLIST])
    judge_id: int = Field(
        description="The ID of the judge whom the feedback is on.",
        examples=[8],
    )
    judge_role: JudgeRole = Field(examples=[JudgeRole.CHAIR])
    is_taken: bool = Field(
        description=(
            "Whether the tournament takes this feedback as the debate is now. "
            "Feedback that is not taken is left out of the judge's feedback scores."
        ),
    )
    score: int = Field(examples=[7])
    comments: str = Field(examples=["Gave every judge time to speak."])

    @classmethod
    def from_schema(cls, piece: db_schemas.FeedbackFromJudge) -> Self:
        return cls(
            debate_id=piece.debate_id,
            round_id=piece.round_id,
            giver_id=piece.giver_id,
            giver_role=piece.giver_role,
            judge_id=piece.judge_id,
            judge_role=piece.judge_role,
            is_taken=piece.is_taken,
            score=piece.score,
            comments=piece.comments,
        )


@final
class PathFromTeam(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["team"]
    team_id: StrictPositiveInt64 = Field(examples=[17])
    judge_id: StrictPositiveInt64 = Field(examples=[8])

    def to_domain(self) -> feedback.Path:
        return feedback.Path(feedback.FromTeam(self.team_id), JudgeId(self.judge_id))


@final
class PathFromJudge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["judge"]
    giver_id: StrictPositiveInt64 = Field(
        description="The ID of the judge who can give the feedback.",
        examples=[9],
    )
    judge_id: StrictPositiveInt64 = Field(
        description="The ID of the judge whom the feedback is on.",
        examples=[8],
    )

    def to_domain(self) -> feedback.Path:
        giver = feedback.FromJudge(JudgeId(self.giver_id))
        return feedback.Path(giver, JudgeId(self.judge_id))


type PathInDebate = Annotated[PathFromTeam | PathFromJudge, Field(discriminator="type")]


def path_from_domain(path: feedback.Path) -> PathInDebate:
    match path.giver:
        case feedback.FromTeam(team_id=team_id):
            return PathFromTeam(type="team", team_id=team_id, judge_id=path.judge_id)
        case feedback.FromJudge(judge_id=giver_id):
            return PathFromJudge(
                type="judge",
                giver_id=giver_id,
                judge_id=path.judge_id,
            )
        case _:  # pragma: no cover
            assert_never(path.giver)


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
class FeedbackScores(BaseModel):
    """The scores of the feedback on a judge that the tournament takes."""

    judge_id: int = Field(examples=[8])
    from_teams: list[int] = Field(examples=[[7, 8]])
    from_judges: list[int] = Field(examples=[[6]])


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
