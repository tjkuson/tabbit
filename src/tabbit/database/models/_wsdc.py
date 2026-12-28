# SQLAlchemy's ORM constructors return Any-parameterised types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""What only WSDC tournaments have."""

from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from fractions import Fraction
from typing import Self
from typing import final
from typing import override

from sqlalchemy import CheckConstraint
from sqlalchemy import ColumnElement
from sqlalchemy import Enum
from sqlalchemy import Float
from sqlalchemy import ForeignKey
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy import Index
from sqlalchemy import Integer
from sqlalchemy import UniqueConstraint
from sqlalchemy import and_
from sqlalchemy import cast
from sqlalchemy import column
from sqlalchemy import or_
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import TableName
from tabbit.database.models._base import Base
from tabbit.database.models._shared import AbsentJudge
from tabbit.database.models._shared import Ballot
from tabbit.database.models._shared import DebateResult
from tabbit.database.models._shared import PanelMember
from tabbit.database.models._shared import Tournament
from tabbit.debating import wsdc
from tabbit.debating.formats import Format
from tabbit.debating.judges import JudgeId
from tabbit.debating.results import ResultKind
from tabbit.debating.rounds import RoundKind
from tabbit.debating.wsdc import Side
from tabbit.debating.wsdc import Sides


@final
class WsdcTournament(Tournament):
    __tablename__ = TableName.WSDC_TOURNAMENT
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "tournament_format"],
            [f"{TableName.TOURNAMENT}.id", f"{TableName.TOURNAMENT}.format"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"tournament_format = '{Format.WSDC.name}'",
            name="ck_wsdc_tournament_format",
        ),
    )
    __mapper_args__ = frozendict(
        polymorphic_identity=Format.WSDC,
        polymorphic_load="inline",
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_format: Mapped[Format] = mapped_column(Enum(Format))
    draw_method: Mapped[wsdc.DrawMethod] = mapped_column(
        Enum(wsdc.DrawMethod, create_constraint=True),
    )
    ballot_count: Mapped[wsdc.BallotCount] = mapped_column(
        Enum(wsdc.BallotCount, create_constraint=True),
    )

    @override
    def regulations(self) -> wsdc.Regulations:
        return wsdc.Regulations(
            draw_method=self.draw_method,
            ballot_count=self.ballot_count,
        )


@final
class WsdcStart(Base):
    """How many teams a WSDC tournament started with, which some of its rules go by.

    It counts the competing teams when the first draw was made, without any that had
    withdrawn from Round 1. If that draw is deleted, the next first draw counts them
    again.
    """

    __tablename__ = TableName.WSDC_START
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "format"],
            [f"{TableName.TOURNAMENT}.id", f"{TableName.TOURNAMENT}.format"],
            ondelete="CASCADE",
        ),
        CheckConstraint(f"format = '{Format.WSDC.name}'", name="ck_wsdc_start_format"),
        CheckConstraint("team_count >= 0", name="ck_wsdc_start_team_count"),
    )

    tournament_id: Mapped[int] = mapped_column(primary_key=True)
    format: Mapped[Format] = mapped_column(Enum(Format))
    team_count: Mapped[int]


@final
class WsdcWalkover(DebateResult):
    __mapper_args__ = frozendict(polymorphic_identity=ResultKind.WSDC_WALKOVER)

    absent_teams: Mapped[list[WsdcAbsentTeam]] = relationship(lazy="raise")

    def to_domain(self) -> wsdc.Walkover:
        return wsdc.Walkover(
            frozenset(absent_team.team_id for absent_team in self.absent_teams),
        )


@final
class WsdcPanelDecision(DebateResult):
    """The senior judge, if there is one, has to be one of those with a ballot.

    SQLite checks that at the end of the transaction, as the ballots are saved after
    this.
    """

    __tablename__ = TableName.WSDC_PANEL_DECISION
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [f"{TableName.DEBATE_RESULT}.debate_id", f"{TableName.DEBATE_RESULT}.kind"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "senior_judge_id"],
            [f"{TableName.BALLOT}.debate_id", f"{TableName.BALLOT}.judge_id"],
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.WSDC_PANEL_DECISION.name}'",
            name="ck_wsdc_panel_decision_result_kind",
        ),
    )
    __mapper_args__ = frozendict(polymorphic_identity=ResultKind.WSDC_PANEL_DECISION)

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
    senior_judge_id: Mapped[int | None]

    announced_speakers: Mapped[list[WsdcAnnouncedSpeaker]] = relationship(
        order_by="WsdcAnnouncedSpeaker.sequence",
        lazy="raise",
    )
    speeches: Mapped[list[WsdcSpeech]] = relationship(
        order_by="WsdcSpeech.sequence",
        lazy="raise",
    )
    panel: Mapped[list[PanelMember]] = relationship(lazy="raise")

    @classmethod
    def from_domain(
        cls,
        tournament_id: int,
        debate_id: int,
        round_kind: RoundKind,
        team_ids: Mapping[Side, int],
        decision: wsdc.PanelDecision,
    ) -> Self:
        ballots = {
            judge_id: Ballot(tournament_id=tournament_id, judge_id=judge_id)
            for judge_id in decision.by_judge
        }
        absent_judges = [
            AbsentJudge(tournament_id=tournament_id, judge_id=judge_id)
            for judge_id in decision.absent
        ]
        announced = {
            side: [
                WsdcAnnouncedSpeaker(
                    team_id=team_id,
                    sequence=sequence,
                    speaker_id=speaker_id,
                )
                for sequence, speaker_id in enumerate(
                    decision.speakers.of(side).announced,
                    start=1,
                )
            ]
            for side, team_id in team_ids.items()
        }
        return cls(
            debate_id=debate_id,
            round_kind=round_kind,
            format=Format.WSDC,
            senior_judge_id=(
                None
                if decision.senior_judge_id is wsdc.NoSeniorJudge
                else decision.senior_judge_id
            ),
            panel=[*ballots.values(), *absent_judges],
            announced_speakers=[
                speaker for of_team in announced.values() for speaker in of_team
            ],
            speeches=[
                speech
                for side in team_ids
                for speech in WsdcSpeech.from_team(
                    announced[side],
                    decision.speakers.of(side),
                    [
                        WsdcMarks.from_team(ballots[judge_id], ballot.marks.of(side))
                        for judge_id, ballot in decision.by_judge.items()
                    ],
                )
            ],
        )

    def to_domain(self, team_ids: Mapping[Side, int]) -> wsdc.PanelDecision:
        proposition_id = team_ids[Side.PROPOSITION]
        opposition_id = team_ids[Side.OPPOSITION]
        opposition_marks = self._marks_of(opposition_id)
        by_judge = {
            judge_id: wsdc.JudgeBallot(
                Sides(proposition=marks, opposition=opposition_marks[judge_id]),
            )
            for judge_id, marks in self._marks_of(proposition_id).items()
        }
        return wsdc.PanelDecision(
            speakers=Sides(
                proposition=self._speakers_of(proposition_id),
                opposition=self._speakers_of(opposition_id),
            ),
            by_judge=frozendict(by_judge),
            absent=frozenset(
                JudgeId(member.judge_id)
                for member in self.panel
                if isinstance(member, AbsentJudge)
            ),
            senior_judge_id=(
                wsdc.NoSeniorJudge
                if self.senior_judge_id is None
                else JudgeId(self.senior_judge_id)
            ),
        )

    def _speakers_of(self, team_id: int) -> wsdc.TeamSpeakers:
        announced_first, announced_second, announced_third = (
            speaker.speaker_id
            for speaker in self.announced_speakers
            if speaker.team_id == team_id
        )
        first, second, third, reply = (
            speech.speaker_id for speech in self._speeches_of(team_id)
        )
        return wsdc.TeamSpeakers(
            announced=(announced_first, announced_second, announced_third),
            substantive=(first, second, third),
            reply=reply,
        )

    def _marks_of(self, team_id: int) -> dict[JudgeId, wsdc.TeamMarks]:
        first, second, third, reply = (
            {JudgeId(marks.judge_id): marks for marks in speech.marks}
            for speech in self._speeches_of(team_id)
        )
        return {
            judge_id: wsdc.TeamMarks(
                substantive=(
                    first[judge_id].to_substantive(),
                    second[judge_id].to_substantive(),
                    third[judge_id].to_substantive(),
                ),
                reply=marks.to_reply(),
            )
            for judge_id, marks in sorted(reply.items())
        }

    def _speeches_of(self, team_id: int) -> list[WsdcSpeech]:
        return [speech for speech in self.speeches if speech.team_id == team_id]


@final
class WsdcAnnouncedSpeaker(Base):
    """Whom a team announced as its first, second, or third speaker in a debate."""

    __tablename__ = TableName.WSDC_ANNOUNCED_SPEAKER
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
        ),
        UniqueConstraint(
            "debate_id",
            "team_id",
            "speaker_id",
            name="uq_wsdc_announced_speaker_debate_team_speaker",
        ),
        CheckConstraint(
            "sequence BETWEEN 1 AND 3",
            name="ck_wsdc_announced_speaker_sequence",
        ),
        Index("ix_wsdc_announced_speaker_team_id_speaker_id", "team_id", "speaker_id"),
    )

    debate_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.WSDC_PANEL_DECISION}.debate_id", ondelete="CASCADE"),
        primary_key=True,
    )
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int]


@final
class WsdcSpeech(Base):
    """Who gave a speech in a WSDC debate. A team's fourth speech is its reply."""

    __tablename__ = TableName.WSDC_SPEECH
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id", "speaker_id"],
            [
                f"{TableName.WSDC_ANNOUNCED_SPEAKER}.debate_id",
                f"{TableName.WSDC_ANNOUNCED_SPEAKER}.team_id",
                f"{TableName.WSDC_ANNOUNCED_SPEAKER}.speaker_id",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint("sequence BETWEEN 1 AND 4", name="ck_wsdc_speech_sequence"),
    )

    debate_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.WSDC_PANEL_DECISION}.debate_id", ondelete="CASCADE"),
        primary_key=True,
    )
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int]

    speaker: Mapped[WsdcAnnouncedSpeaker] = relationship(
        lazy="raise",
        overlaps="speeches",
    )
    marks: Mapped[list[WsdcMarks]] = relationship(lazy="raise")

    @classmethod
    def from_team(
        cls,
        announced: Collection[WsdcAnnouncedSpeaker],
        speakers: wsdc.TeamSpeakers,
        marks_by_judge: Collection[Sequence[WsdcMarks]],
    ) -> list[Self]:
        """List a team's speeches. Each judge's marks are in speaking order."""
        by_id = {speaker.speaker_id: speaker for speaker in announced}
        speaker_ids = [*speakers.substantive, speakers.reply]
        marks_by_speech = zip(*marks_by_judge, strict=True)
        return [
            cls(speaker=by_id[speaker_id], sequence=sequence, marks=list(marks))
            for sequence, (speaker_id, marks) in enumerate(
                zip(speaker_ids, marks_by_speech, strict=True),
                start=1,
            )
        ]


def _is_allowed(
    mark: ColumnElement[float], range_: wsdc.MarkRange
) -> ColumnElement[bool]:
    return and_(
        mark.between(range_.lowest, range_.highest),
        mark * 2 == cast(mark * 2, Integer),
    )


@final
class WsdcMarks(Base):
    """What one judge gave a speech in a WSDC debate.

    Marks go up in halves, which floating-point numbers hold exactly. A reply has 0
    for points of information, because nobody can offer them during replies.
    """

    __tablename__ = TableName.WSDC_MARKS
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id", "sequence"],
            [
                f"{TableName.WSDC_SPEECH}.debate_id",
                f"{TableName.WSDC_SPEECH}.team_id",
                f"{TableName.WSDC_SPEECH}.sequence",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [f"{TableName.BALLOT}.debate_id", f"{TableName.BALLOT}.judge_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            or_(
                and_(
                    column("sequence") <= 3,
                    _is_allowed(
                        column("style", Float), wsdc.SubstantiveMarks.style_range
                    ),
                    _is_allowed(
                        column("content", Float), wsdc.SubstantiveMarks.content_range
                    ),
                    _is_allowed(
                        column("strategy", Float), wsdc.SubstantiveMarks.strategy_range
                    ),
                    _is_allowed(
                        column("points_of_information", Float),
                        wsdc.SubstantiveMarks.points_of_information_range,
                    ),
                    _is_allowed(
                        column("style", Float)
                        + column("content", Float)
                        + column("strategy", Float)
                        + column("points_of_information", Float),
                        wsdc.SubstantiveMarks.total_range,
                    ),
                ),
                and_(
                    column("sequence") == 4,
                    _is_allowed(column("style", Float), wsdc.ReplyMarks.style_range),
                    _is_allowed(
                        column("content", Float), wsdc.ReplyMarks.content_range
                    ),
                    _is_allowed(
                        column("strategy", Float), wsdc.ReplyMarks.strategy_range
                    ),
                    column("points_of_information") == 0,
                ),
            ),
            name="ck_wsdc_marks_allowed",
        ),
        Index("ix_wsdc_marks_debate_id_judge_id", "debate_id", "judge_id"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    style: Mapped[float]
    content: Mapped[float]
    strategy: Mapped[float]
    points_of_information: Mapped[float]

    ballot: Mapped[Ballot] = relationship(lazy="raise", overlaps="marks")

    @classmethod
    def from_team(cls, ballot: Ballot, marks: wsdc.TeamMarks) -> list[Self]:
        substantive = [
            cls(
                ballot=ballot,
                style=float(speech.style),
                content=float(speech.content),
                strategy=float(speech.strategy),
                points_of_information=float(speech.points_of_information),
            )
            for speech in marks.substantive
        ]
        reply = cls(
            ballot=ballot,
            style=float(marks.reply.style),
            content=float(marks.reply.content),
            strategy=float(marks.reply.strategy),
            points_of_information=0,
        )
        return [*substantive, reply]

    def to_substantive(self) -> wsdc.SubstantiveMarks:
        return wsdc.SubstantiveMarks(
            style=Fraction(self.style),
            content=Fraction(self.content),
            strategy=Fraction(self.strategy),
            points_of_information=Fraction(self.points_of_information),
        )

    def to_reply(self) -> wsdc.ReplyMarks:
        return wsdc.ReplyMarks(
            style=Fraction(self.style),
            content=Fraction(self.content),
            strategy=Fraction(self.strategy),
        )


@final
class WsdcAbsentTeam(Base):
    __tablename__ = TableName.WSDC_ABSENT_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [f"{TableName.DEBATE_RESULT}.debate_id", f"{TableName.DEBATE_RESULT}.kind"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.WSDC_WALKOVER.name}'",
            name="ck_wsdc_absent_team_result_kind",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
