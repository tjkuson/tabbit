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
from sqlalchemy import Enum
from sqlalchemy import Float
from sqlalchemy import ForeignKey
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy import Index
from sqlalchemy import UniqueConstraint
from sqlalchemy import and_
from sqlalchemy import column
from sqlalchemy import or_
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import TableName
from tabbit.database.models._base import Base
from tabbit.database.models._shared import Ballot
from tabbit.database.models._shared import BreakDebate
from tabbit.database.models._shared import Debate
from tabbit.database.models._shared import DebateResult
from tabbit.database.models._shared import PanelDecision
from tabbit.database.models._shared import Round
from tabbit.database.models._shared import Ruling
from tabbit.database.models._shared import Tournament
from tabbit.database.models._shared import is_allowed
from tabbit.database.models._shared import list_rounds
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.formats import Format
from tabbit.debating.formats import Regulations
from tabbit.debating.formats import ResultKind
from tabbit.debating.formats import TabbitResultKindError
from tabbit.debating.formats import wsdc
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.positions import positions_after_toss
from tabbit.debating.regulations import Stage
from tabbit.debating.regulations import TabbitOtherFormatError
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.teams import Entrant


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

    @classmethod
    def from_regulations(cls, regulations: wsdc.Regulations) -> Self:
        model = cls()
        model._adopt(regulations)
        return model

    @override
    def change_regulations(self, regulations: Regulations, stage: Stage, /) -> None:
        if not isinstance(regulations, wsdc.Regulations):
            raise TabbitOtherFormatError
        self.regulations().check_change(regulations, stage)
        self._adopt(regulations)

    def _adopt(self, regulations: wsdc.Regulations) -> None:
        self.draw_method = regulations.draw_method
        self.ballot_count = regulations.ballot_count

    @override
    def to_preliminary(
        self,
        debate: Debate,
        schedule: DrawSchedule,
    ) -> wsdc.PreliminaryDebate:
        positions = debate.positions_drawn(Side)
        withdrawn = debate.withdrawn()
        if len(withdrawn) > 0:
            outcome = wsdc.Forfeit(withdrawn, schedule)
        else:
            outcome = _to_outcome(positions, debate.result)
        return wsdc.PreliminaryDebate(positions=positions, outcome=outcome)

    @override
    def to_elimination(
        self,
        debate: Debate,
        break_debate: BreakDebate,
    ) -> wsdc.EliminationDebateBeforeToss | wsdc.EliminationDebate:
        places = debate.positions_drawn(BracketPlace)
        if debate.toss is None:
            match debate.result:
                case WsdcWalkover() | Ruling():
                    outcome = debate.result.to_domain()
                case None:
                    outcome = Undecided
                case _:  # pragma: no cover
                    raise TabbitResultKindError
            return wsdc.EliminationDebateBeforeToss(positions=places, outcome=outcome)
        else:
            positions = positions_after_toss(places, Side, debate.toss.first_team_id)
            return wsdc.EliminationDebate(
                positions=positions,
                outcome=_to_outcome(positions, debate.result),
            )

    @override
    def to_tab(
        self,
        entrants: Mapping[int, Entrant],
        rounds: Mapping[Round, Sequence[Debate]],
        schedule: DrawSchedule,
    ) -> wsdc.Tab:
        return wsdc.Tab(
            entrants=entrants,
            rounds=list_rounds(rounds, self.to_preliminary, schedule),
            regulations=self.regulations(),
            schedule=schedule,
        )


def _to_outcome(
    positions: TeamPositions[Side],
    result: DebateResult | None,
) -> wsdc.Result | Undecided:
    match result:
        case WsdcPanelDecision():
            return result.to_domain(positions)
        case WsdcWalkover() | Ruling():
            return result.to_domain()
        case None:
            return Undecided
        case _:  # pragma: no cover
            raise TabbitResultKindError


@final
class WsdcWalkover(DebateResult):
    __mapper_args__ = frozendict(polymorphic_identity=ResultKind.WSDC_WALKOVER)

    absent_teams: Mapped[list[WsdcAbsentTeam]] = relationship(lazy="raise")

    @classmethod
    def from_domain(cls, details: DebateDetails, walkover: wsdc.Walkover) -> Self:
        return cls(
            debate_id=details.id,
            round_kind=details.round.kind,
            format=Format.WSDC,
            absent_teams=[
                WsdcAbsentTeam(team_id=team_id) for team_id in walkover.absent
            ],
        )

    def to_domain(self) -> wsdc.Walkover:
        return wsdc.Walkover(
            frozenset(absent_team.team_id for absent_team in self.absent_teams),
        )


@final
class WsdcPanelDecision(PanelDecision):
    """The casting vote is that of the senior judge."""

    __mapper_args__ = frozendict(polymorphic_identity=ResultKind.WSDC_PANEL_DECISION)

    announced_speakers: Mapped[list[WsdcAnnouncedSpeaker]] = relationship(
        order_by="WsdcAnnouncedSpeaker.sequence",
        lazy="raise",
    )
    speeches: Mapped[list[WsdcSpeech]] = relationship(
        order_by="WsdcSpeech.sequence",
        lazy="raise",
    )

    @classmethod
    def from_domain(cls, details: DebateDetails, decision: wsdc.PanelDecision) -> Self:
        model = cls(
            debate_id=details.id,
            round_kind=details.round.kind,
            format=Format.WSDC,
        )
        ballots = model.record_panel(
            details.round.tournament_id,
            gave=decision.ballots.by_judge.keys(),
            absent=decision.absent,
            casting_vote=decision.casting_vote,
        )
        for side in Side:
            speakers = decision.speakers.of(side)
            announced = [
                WsdcAnnouncedSpeaker(
                    team_id=details.teams[side].id,
                    sequence=sequence,
                    speaker_id=speaker_id,
                )
                for sequence, speaker_id in enumerate(speakers.announced, start=1)
            ]
            model.announced_speakers += announced
            model.speeches += WsdcSpeech.from_team(
                announced,
                speakers,
                [
                    WsdcMarks.from_team(ballots[judge_id], ballot.marks.of(side))
                    for judge_id, ballot in decision.ballots.by_judge.items()
                ],
            )
        return model

    def to_domain(self, positions: TeamPositions[Side]) -> wsdc.PanelDecision:
        team_ids = [positions.team_ids[side] for side in Side]
        return wsdc.PanelDecision(
            speakers=ByPosition.in_order(Side, map(self._speakers_of, team_ids)),
            ballots=self.to_ballots(
                ByPosition.in_order(Side, map(self._marks_of, team_ids)),
            ),
            casting_vote=self.casting_vote,
            absent=self.absent(),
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
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [
                f"{TableName.PANEL_DECISION}.debate_id",
                f"{TableName.PANEL_DECISION}.result_kind",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.WSDC_PANEL_DECISION.name}'",
            name="ck_wsdc_announced_speaker_result_kind",
        ),
        CheckConstraint(
            "sequence BETWEEN 1 AND 3",
            name="ck_wsdc_announced_speaker_sequence",
        ),
        Index("ix_wsdc_announced_speaker_team_id_speaker_id", "team_id", "speaker_id"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int]
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))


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
        ForeignKey(f"{TableName.PANEL_DECISION}.debate_id", ondelete="CASCADE"),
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
                    is_allowed(
                        column("style", Float), wsdc.SubstantiveMarks.style_range
                    ),
                    is_allowed(
                        column("content", Float), wsdc.SubstantiveMarks.content_range
                    ),
                    is_allowed(
                        column("strategy", Float), wsdc.SubstantiveMarks.strategy_range
                    ),
                    is_allowed(
                        column("points_of_information", Float),
                        wsdc.SubstantiveMarks.points_of_information_range,
                    ),
                    is_allowed(
                        column("style", Float)
                        + column("content", Float)
                        + column("strategy", Float)
                        + column("points_of_information", Float),
                        wsdc.SubstantiveMarks.total_range,
                    ),
                ),
                and_(
                    column("sequence") == 4,
                    is_allowed(column("style", Float), wsdc.ReplyMarks.style_range),
                    is_allowed(column("content", Float), wsdc.ReplyMarks.content_range),
                    is_allowed(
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
