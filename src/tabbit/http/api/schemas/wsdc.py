"""The results of WSDC debates."""

from collections.abc import Mapping
from fractions import Fraction
from typing import Literal
from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator

from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.formats import wsdc
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import HalfMark
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.positions import WsdcSide


@final
class WsdcSubstantiveMarks(BaseModel):
    """The marks for a main speech. Their total has to be from 60 to 80."""

    model_config = ConfigDict(extra="forbid")

    style: HalfMark = Field(
        ge=wsdc.SubstantiveMarks.style_range.lowest,
        le=wsdc.SubstantiveMarks.style_range.highest,
        examples=[28],
    )
    content: HalfMark = Field(
        ge=wsdc.SubstantiveMarks.content_range.lowest,
        le=wsdc.SubstantiveMarks.content_range.highest,
        examples=[28.5],
    )
    strategy: HalfMark = Field(
        ge=wsdc.SubstantiveMarks.strategy_range.lowest,
        le=wsdc.SubstantiveMarks.strategy_range.highest,
        examples=[14],
    )
    points_of_information: HalfMark = Field(
        default=0,
        ge=wsdc.SubstantiveMarks.points_of_information_range.lowest,
        le=wsdc.SubstantiveMarks.points_of_information_range.highest,
        description=(
            "An adjustment for a speaker whose points of information were much worse "
            "or better than their speech."
        ),
        examples=[1],
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, marks: wsdc.SubstantiveMarks) -> Self:
        return cls(
            style=float(marks.style),
            content=float(marks.content),
            strategy=float(marks.strategy),
            points_of_information=float(marks.points_of_information),
        )

    def to_domain(self) -> wsdc.SubstantiveMarks:
        return wsdc.SubstantiveMarks(
            style=Fraction(self.style),
            content=Fraction(self.content),
            strategy=Fraction(self.strategy),
            points_of_information=Fraction(self.points_of_information),
        )


@final
class WsdcReplyMarks(BaseModel):
    """The marks for a reply, which are out of half as much as for a main speech."""

    model_config = ConfigDict(extra="forbid")

    style: HalfMark = Field(
        ge=wsdc.ReplyMarks.style_range.lowest,
        le=wsdc.ReplyMarks.style_range.highest,
        examples=[14],
    )
    content: HalfMark = Field(
        ge=wsdc.ReplyMarks.content_range.lowest,
        le=wsdc.ReplyMarks.content_range.highest,
        examples=[14.5],
    )
    strategy: HalfMark = Field(
        ge=wsdc.ReplyMarks.strategy_range.lowest,
        le=wsdc.ReplyMarks.strategy_range.highest,
        examples=[7],
    )

    @classmethod
    def from_domain(cls, marks: wsdc.ReplyMarks) -> Self:
        return cls(
            style=float(marks.style),
            content=float(marks.content),
            strategy=float(marks.strategy),
        )

    def to_domain(self) -> wsdc.ReplyMarks:
        return wsdc.ReplyMarks(
            style=Fraction(self.style),
            content=Fraction(self.content),
            strategy=Fraction(self.strategy),
        )


@final
class WsdcTeamMarks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    substantive: tuple[
        WsdcSubstantiveMarks,
        WsdcSubstantiveMarks,
        WsdcSubstantiveMarks,
    ] = Field(
        description="The marks for the team's three main speeches, in speaking order.",
    )
    reply: WsdcReplyMarks

    @classmethod
    def from_domain(cls, marks: wsdc.TeamMarks) -> Self:
        first, second, third = marks.substantive
        return cls(
            substantive=(
                WsdcSubstantiveMarks.from_domain(first),
                WsdcSubstantiveMarks.from_domain(second),
                WsdcSubstantiveMarks.from_domain(third),
            ),
            reply=WsdcReplyMarks.from_domain(marks.reply),
        )

    def to_domain(self) -> wsdc.TeamMarks:
        first, second, third = self.substantive
        return wsdc.TeamMarks(
            substantive=(first.to_domain(), second.to_domain(), third.to_domain()),
            reply=self.reply.to_domain(),
        )


@final
class WsdcJudgeBallot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(examples=[42])
    vote: WsdcSide = Field(
        description=(
            "The side that the judge has written down as the winner. It has to be the "
            "one with the higher total, or there is a mistake in the ballot."
        ),
    )
    marks: Mapping[WsdcSide, WsdcTeamMarks] = Field(min_length=len(Side))

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(
        cls,
        judge_id: JudgeId,
        ballot: JudgeBallot[Side, wsdc.TeamMarks],
    ) -> Self:
        return cls(
            judge_id=judge_id,
            vote=ballot.vote,
            marks={
                side: WsdcTeamMarks.from_domain(marks)
                for side, marks in ballot.marks.values.items()
            },
        )

    def to_domain(self) -> JudgeBallot[Side, wsdc.TeamMarks]:
        marks = {side: marks.to_domain() for side, marks in self.marks.items()}
        return JudgeBallot.handed_in(self.vote, ByPosition(Side, frozendict(marks)))


@final
class WsdcSpeakers(BaseModel):
    """A team's speakers in a debate, by ID.

    A main speech by anyone but the speaker announced for it is a substitute speech, and
    so is a reply by the third speaker. It counts for the team, but not for its speaker.
    """

    model_config = ConfigDict(extra="forbid")

    announced: tuple[
        StrictPositiveInt64,
        StrictPositiveInt64,
        StrictPositiveInt64,
    ] = Field(
        description="The speakers whom the team announced, in speaking order.",
        examples=[[1, 2, 3]],
    )
    substantive: tuple[
        StrictPositiveInt64,
        StrictPositiveInt64,
        StrictPositiveInt64,
    ] = Field(
        description="Who gave each main speech, in speaking order.",
        examples=[[1, 2, 3]],
    )
    reply: StrictPositiveInt64 = Field(
        description="Who gave the reply.",
        examples=[1],
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, speakers: wsdc.TeamSpeakers) -> Self:
        return cls(
            announced=speakers.announced,
            substantive=speakers.substantive,
            reply=speakers.reply,
        )

    def to_domain(self) -> wsdc.TeamSpeakers:
        return wsdc.TeamSpeakers(
            announced=self.announced,
            substantive=self.substantive,
            reply=self.reply,
        )


@final
class WsdcPanelDecision(BaseModel):
    """What a panel decided, from the ballots of its judges.

    Every judge who has a vote in the debate is either in `ballots` or in
    `absent_judge_ids`.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["wsdc_panel_decision"]
    revision: DebateRevision
    speakers: Mapping[WsdcSide, WsdcSpeakers] = Field(min_length=len(Side))
    ballots: list[WsdcJudgeBallot] = Field(min_length=1)
    absent_judge_ids: list[StrictPositiveInt64] = Field(
        description=(
            "The IDs of the judges who should have given a ballot but did not come, or "
            "did not stay to the end. Rule 11.9(c) decides who wins the ballots that "
            "they would have given. One who was replaced is not absent: take them off "
            "the debate instead."
        ),
        examples=[[]],
    )
    senior_judge_id: StrictPositiveInt64 | None = Field(
        default=None,
        description=(
            "The ID of the judge whom the chief adjudicator named as the most senior. "
            "They have the casting vote, so this is needed if the ballots are evenly "
            "split."
        ),
        examples=[42],
    )

    @field_validator("ballots")
    @classmethod
    def check_for_repeats(cls, ballots: list[WsdcJudgeBallot]) -> list[WsdcJudgeBallot]:
        if len({ballot.judge_id for ballot in ballots}) < len(ballots):
            raise ValueError("A judge can only give one ballot.")
        return ballots

    @field_validator("absent_judge_ids")
    @classmethod
    def check_absent_judges_for_repeats(cls, judge_ids: list[int]) -> list[int]:
        if len(set(judge_ids)) < len(judge_ids):
            raise ValueError("A judge can only be listed once.")
        return judge_ids

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, decision: wsdc.PanelDecision, revision: int) -> Self:
        return cls(
            type="wsdc_panel_decision",
            revision=revision,
            speakers={
                side: WsdcSpeakers.from_domain(speakers)
                for side, speakers in decision.speakers.values.items()
            },
            ballots=[
                WsdcJudgeBallot.from_domain(judge_id, ballot)
                for judge_id, ballot in sorted(decision.ballots.by_judge.items())
            ],
            absent_judge_ids=sorted(decision.absent),
            senior_judge_id=(
                None
                if decision.casting_vote is NoCastingVote
                else decision.casting_vote
            ),
        )

    def to_domain(self) -> wsdc.PanelDecision:
        speakers = {side: named.to_domain() for side, named in self.speakers.items()}
        by_judge = {
            JudgeId(ballot.judge_id): ballot.to_domain() for ballot in self.ballots
        }
        return wsdc.PanelDecision(
            speakers=ByPosition(Side, frozendict(speakers)),
            ballots=PanelBallots(frozendict(by_judge)),
            casting_vote=(
                NoCastingVote
                if self.senior_judge_id is None
                else JudgeId(self.senior_judge_id)
            ),
            absent=frozenset(JudgeId(judge_id) for judge_id in self.absent_judge_ids),
        )


@final
class WsdcWalkover(BaseModel):
    """A debate that was not held. A team that was there wins it by three ballots."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["wsdc_walkover"]
    revision: DebateRevision
    absent_team_ids: list[StrictPositiveInt64] = Field(
        min_length=1,
        description=(
            "The IDs of the teams that did not take part. If neither did, both lose, "
            "which can only happen in a preliminary round."
        ),
        examples=[[42]],
    )

    @field_validator("absent_team_ids")
    @classmethod
    def check_for_repeats(cls, team_ids: list[int]) -> list[int]:
        if len(set(team_ids)) < len(team_ids):
            raise ValueError("A team can only be listed once.")
        return team_ids

    @classmethod
    def from_domain(cls, walkover: wsdc.Walkover, revision: int) -> Self:
        return cls(
            type="wsdc_walkover",
            revision=revision,
            absent_team_ids=sorted(walkover.absent),
        )

    def to_domain(self) -> wsdc.Walkover:
        return wsdc.Walkover(frozenset(self.absent_team_ids))


@final
class WsdcJudgedTeamResult(BaseModel):
    type: Literal["wsdc_judged"]
    team_id: int = Field(examples=[42])
    has_won: bool
    ballots: int = Field(
        description=(
            "The ballots that the team won, with those that rule 11.9(c) gives it for "
            "judges who were missing."
        ),
        examples=[3],
    )
    votes: int = Field(
        description="How many judges gave the team their vote.",
        examples=[2],
    )
    score: float = Field(
        description="What the judges gave the team's speeches in all, on average.",
        examples=[256.25],
    )

    @classmethod
    def from_domain(cls, team_id: int, result: wsdc.JudgedTeamResult) -> Self:
        return cls(
            type="wsdc_judged",
            team_id=team_id,
            has_won=result.has_won,
            ballots=result.ballots_for,
            votes=result.votes_for,
            score=float(result.score),
        )


@final
class WsdcWalkoverTeamResult(BaseModel):
    """How a team did in a debate that was not held.

    One that was absent, or that has withdrawn from the tournament, lost it.
    """

    type: Literal["wsdc_walkover"]
    team_id: int = Field(examples=[42])
    has_won: bool
    ballots: int = Field(examples=[3])

    @classmethod
    def from_domain(cls, team_id: int, result: wsdc.WalkoverTeamResult) -> Self:
        return cls(
            type="wsdc_walkover",
            team_id=team_id,
            has_won=result.has_won,
            ballots=result.ballots_for,
        )


@final
class WsdcUnopposedTeamResult(BaseModel):
    """A team whose opponent has withdrawn from the tournament.

    What it is given for the debate depends on how it does in its others, as the
    preliminary rounds were all drawn in advance. If they are drawn round by round, it
    wins by walkover.
    """

    type: Literal["wsdc_unopposed"]
    team_id: int = Field(examples=[42])
