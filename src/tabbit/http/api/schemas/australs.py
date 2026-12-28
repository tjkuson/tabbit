"""The results of Australs debates."""

from collections.abc import Mapping
from fractions import Fraction
from typing import Annotated
from typing import Literal
from typing import Self
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator

from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.formats import australs
from tabbit.debating.formats.australs import IronPersonPermission
from tabbit.debating.formats.australs import NotIronPerson
from tabbit.debating.formats.australs import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import HalfMark
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.positions import AustralsSide

type AustralsMarkLimit = Annotated[
    int,
    Field(
        ge=australs.MarkingScale.limits.lowest, le=australs.MarkingScale.limits.highest
    ),
]

type AustralsMark = Annotated[
    HalfMark,
    Field(
        ge=australs.MarkingScale.limits.lowest,
        le=australs.MarkingScale.limits.highest,
    ),
]


@final
class AustralsTeamMarks(BaseModel):
    """What a judge gave a team's speeches, on the tournament's marking scale."""

    model_config = ConfigDict(extra="forbid")

    substantive: tuple[AustralsMark, AustralsMark, AustralsMark] = Field(
        description="The marks for the team's three main speeches, in speaking order.",
        examples=[[75, 76, 74]],
    )
    reply: AustralsMark = Field(examples=[37.5])

    @classmethod
    def from_domain(cls, marks: australs.TeamMarks) -> Self:
        first, second, third = marks.substantive
        return cls(
            substantive=(float(first), float(second), float(third)),
            reply=float(marks.reply),
        )

    def to_domain(self) -> australs.TeamMarks:
        first, second, third = self.substantive
        return australs.TeamMarks(
            substantive=(Fraction(first), Fraction(second), Fraction(third)),
            reply=Fraction(self.reply),
        )


@final
class AustralsJudgeBallot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(examples=[42])
    vote: AustralsSide = Field(
        description=(
            "The side that the judge has written down as the winner. It has to be the "
            "one with the higher total, or there is a mistake in the ballot."
        ),
    )
    marks: Mapping[AustralsSide, AustralsTeamMarks] = Field(min_length=len(Side))

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(
        cls,
        judge_id: JudgeId,
        ballot: JudgeBallot[Side, australs.TeamMarks],
    ) -> Self:
        return cls(
            judge_id=judge_id,
            vote=ballot.vote,
            marks={
                side: AustralsTeamMarks.from_domain(marks)
                for side, marks in ballot.marks.values.items()
            },
        )

    def to_domain(self) -> JudgeBallot[Side, australs.TeamMarks]:
        marks = {side: marks.to_domain() for side, marks in self.marks.items()}
        return JudgeBallot.handed_in(self.vote, ByPosition(Side, frozendict(marks)))


@final
class AustralsSpeakers(BaseModel):
    """Who gave each of a team's speeches, by ID.

    If a speaker is missing, another can give two of the main speeches, and the team is
    iron-person. The better speech counts for that speaker, and both count for the team.
    """

    model_config = ConfigDict(extra="forbid")

    substantive: tuple[
        StrictPositiveInt64,
        StrictPositiveInt64,
        StrictPositiveInt64,
    ] = Field(
        description="Who gave each main speech, in speaking order.",
        examples=[[1, 2, 3]],
    )
    reply: StrictPositiveInt64 = Field(
        description="Who gave the reply, which the third speaker cannot.",
        examples=[1],
    )
    iron_person_permission: IronPersonPermission | MISSING = Field(
        default=MISSING,
        description=(
            "Whether the Adjudication Core or the Equity Team let the team be "
            "iron-person. A team without permission cannot break. Give this if one "
            "speaker gave two of the main speeches, and only then."
        ),
        examples=[IronPersonPermission.GIVEN],
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, speakers: australs.TeamSpeakers) -> Self:
        return cls(
            substantive=speakers.substantive,
            reply=speakers.reply,
            iron_person_permission=(
                MISSING
                if speakers.iron_person is NotIronPerson
                else speakers.iron_person
            ),
        )

    def to_domain(self) -> australs.TeamSpeakers:
        return australs.TeamSpeakers(
            substantive=self.substantive,
            reply=self.reply,
            iron_person=(
                NotIronPerson
                if self.iron_person_permission is MISSING
                else self.iron_person_permission
            ),
        )


@final
class AustralsPanelDecision(BaseModel):
    """What a panel decided, from a ballot by every judge who has a vote in the debate.

    If the votes are level, the team that the chair voted for wins. That judge then has
    to stay in the chair.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["australs_panel_decision"]
    revision: DebateRevision
    speakers: Mapping[AustralsSide, AustralsSpeakers] = Field(min_length=len(Side))
    ballots: list[AustralsJudgeBallot] = Field(min_length=1)

    @field_validator("ballots")
    @classmethod
    def check_for_repeats(
        cls,
        ballots: list[AustralsJudgeBallot],
    ) -> list[AustralsJudgeBallot]:
        if len({ballot.judge_id for ballot in ballots}) < len(ballots):
            raise ValueError("A judge can only give one ballot.")
        return ballots

    @classmethod
    def from_domain(cls, ballot_set: australs.BallotSet, revision: int) -> Self:
        return cls(
            type="australs_panel_decision",
            revision=revision,
            speakers={
                side: AustralsSpeakers.from_domain(speakers)
                for side, speakers in ballot_set.speakers.values.items()
            },
            ballots=[
                AustralsJudgeBallot.from_domain(judge_id, ballot)
                for judge_id, ballot in sorted(ballot_set.ballots.by_judge.items())
            ],
        )

    def to_domain(self) -> australs.BallotSet:
        speakers = {side: named.to_domain() for side, named in self.speakers.items()}
        by_judge = {
            JudgeId(ballot.judge_id): ballot.to_domain() for ballot in self.ballots
        }
        return australs.BallotSet(
            speakers=ByPosition(Side, frozendict(speakers)),
            ballots=PanelBallots(frozendict(by_judge)),
        )


@final
class AustralsTeamResult(BaseModel):
    type: Literal["australs"]
    team_id: int = Field(examples=[42])
    has_won: bool
    votes: int = Field(
        description=(
            "How many judges gave the team their vote. If the teams have as many as "
            "each other, the chair's vote says who won."
        ),
        examples=[2],
    )
    score: float = Field(
        description=(
            "What the judges who agreed with the result gave the team's speeches in "
            "all, on average."
        ),
        examples=[262.5],
    )

    @classmethod
    def from_domain(cls, team_id: int, result: australs.JudgedTeamResult) -> Self:
        return cls(
            type="australs",
            team_id=team_id,
            has_won=result.has_won,
            votes=result.votes,
            score=float(result.score),
        )
