"""The results and standings of WSDC tournaments."""

from fractions import Fraction
from typing import Annotated
from typing import Literal
from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict
from pydantic import field_validator
from pydantic import model_validator

from tabbit.database.schemas.standings import DebateInRound
from tabbit.debating import wsdc
from tabbit.debating.judges import JudgeId
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import StrictPositiveInt64

HalfMark = Annotated[
    float,
    Strict(),
    Field(multiple_of=0.5, allow_inf_nan=False),
]


@final
class Sides[T](BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposition: T
    opposition: T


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
    """One judge's marks, where the team with the higher total has their vote."""

    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(examples=[42])
    marks: Sides[WsdcTeamMarks]

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, judge_id: JudgeId, ballot: wsdc.JudgeBallot) -> Self:
        return cls(
            judge_id=judge_id,
            marks=Sides(
                proposition=WsdcTeamMarks.from_domain(ballot.marks.proposition),
                opposition=WsdcTeamMarks.from_domain(ballot.marks.opposition),
            ),
        )

    def to_domain(self) -> wsdc.JudgeBallot:
        return wsdc.JudgeBallot(
            wsdc.Sides(
                proposition=self.marks.proposition.to_domain(),
                opposition=self.marks.opposition.to_domain(),
            ),
        )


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
    speakers: Sides[WsdcSpeakers]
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
            speakers=Sides(
                proposition=WsdcSpeakers.from_domain(decision.speakers.proposition),
                opposition=WsdcSpeakers.from_domain(decision.speakers.opposition),
            ),
            ballots=[
                WsdcJudgeBallot.from_domain(judge_id, ballot)
                for judge_id, ballot in sorted(decision.by_judge.items())
            ],
            absent_judge_ids=sorted(decision.absent),
            senior_judge_id=(
                None
                if decision.senior_judge_id is wsdc.NoSeniorJudge
                else decision.senior_judge_id
            ),
        )

    def to_domain(self) -> wsdc.PanelDecision:
        return wsdc.PanelDecision(
            speakers=wsdc.Sides(
                proposition=self.speakers.proposition.to_domain(),
                opposition=self.speakers.opposition.to_domain(),
            ),
            by_judge=frozendict(
                {
                    JudgeId(ballot.judge_id): ballot.to_domain()
                    for ballot in self.ballots
                },
            ),
            absent=frozenset(JudgeId(judge_id) for judge_id in self.absent_judge_ids),
            senior_judge_id=(
                wsdc.NoSeniorJudge
                if self.senior_judge_id is None
                else JudgeId(self.senior_judge_id)
            ),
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


@final
class WsdcTeamStanding(BaseModel):
    type: Literal["wsdc"]
    rank: int = Field(
        description="The team's rank, which is shared by teams that are level.",
        examples=[1],
    )
    team_id: int = Field(examples=[42])
    wins: int = Field(
        description="The number of debates that the team won.", examples=[7]
    )
    pending_forfeits: int = Field(
        description=(
            "The number of debates that are not counted yet, as the team's opponent "
            "withdrew from the tournament. By rule 6.4(d), the team's other "
            "preliminary debates decide these, so they count towards `wins` and "
            "`ballots` once all of the others are decided."
        ),
        examples=[0],
    )
    ballots: float = Field(
        description=(
            "The judges' ballots that the team won, as the tournament's regulations "
            "count them."
        ),
        examples=[21],
    )
    average_score: float = Field(
        description=(
            "What the judges gave the team's speeches in a debate, on average. A "
            "walkover does not change it."
        ),
        examples=[256.25],
    )

    @classmethod
    def from_domain(cls, standing: wsdc.TeamStanding) -> Self:
        return cls(
            type="wsdc",
            rank=standing.rank,
            team_id=standing.team_id,
            wins=standing.score.wins,
            pending_forfeits=standing.pending_forfeits,
            ballots=float(standing.score.ballots),
            average_score=float(standing.score.average_score),
        )


@final
class WsdcCountedSpeech(BaseModel):
    round_id: int = Field(examples=[3])
    debate_id: int = Field(examples=[12])
    score: float = Field(
        description="What the judges gave the speech, on average.",
        examples=[72.5],
    )


@final
class WsdcSpeakerStanding(BaseModel):
    type: Literal["wsdc"]
    rank: int = Field(
        description="The speaker's rank, which is shared by speakers that are level.",
        examples=[1],
    )
    speaker_id: int = Field(examples=[42])
    average_score: float = Field(
        description="The average score of the speaker's counted speeches.",
        examples=[72.5],
    )
    speeches: list[WsdcCountedSpeech] = Field(
        description=(
            "The speeches that count, which are those that were not substitute "
            "speeches, in the order of the rounds."
        ),
    )

    @classmethod
    def from_domain(
        cls,
        standing: wsdc.SpeakerStanding[DebateInRound],
    ) -> Self:
        return cls(
            type="wsdc",
            rank=standing.rank,
            speaker_id=standing.speaker_id,
            average_score=float(standing.score.average),
            speeches=[
                WsdcCountedSpeech(
                    round_id=debate.round_id,
                    debate_id=debate.debate_id,
                    score=float(score),
                )
                for debate, score in standing.score.score_by_debate.items()
            ],
        )
