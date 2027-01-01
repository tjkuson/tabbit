# SQLAlchemy's ORM constructors return Any-parameterised types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""What only Australs tournaments have."""

from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from fractions import Fraction
from typing import Self
from typing import assert_never
from typing import final
from typing import override

from sqlalchemy import CheckConstraint
from sqlalchemy import Enum
from sqlalchemy import Float
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy import Index
from sqlalchemy import column
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import TableName
from tabbit.database.models._base import Base
from tabbit.database.models._shared import Ballot
from tabbit.database.models._shared import BreakDebate
from tabbit.database.models._shared import Debate
from tabbit.database.models._shared import PanelDecision
from tabbit.database.models._shared import Round
from tabbit.database.models._shared import Ruling
from tabbit.database.models._shared import Tournament
from tabbit.database.models._shared import is_allowed
from tabbit.database.models._shared import list_rounds
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating import rulings
from tabbit.debating.breaks import BestTeams
from tabbit.debating.breaks import BreakRule
from tabbit.debating.breaks import InstitutionCap
from tabbit.debating.formats import Format
from tabbit.debating.formats import Regulations
from tabbit.debating.formats import ResultKind
from tabbit.debating.formats import TabbitResultKindError
from tabbit.debating.formats import australs
from tabbit.debating.formats.australs import IronPersonPermission
from tabbit.debating.formats.australs import NotIronPerson
from tabbit.debating.formats.australs import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.marks import MarkRange
from tabbit.debating.marks import MarkStep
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
class AustralsTournament(Tournament):
    """The break has no cap on institutions if the two columns for it are null."""

    __tablename__ = TableName.AUSTRALS_TOURNAMENT
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "tournament_format"],
            [f"{TableName.TOURNAMENT}.id", f"{TableName.TOURNAMENT}.format"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"tournament_format = '{Format.AUSTRALS.name}'",
            name="ck_australs_tournament_format",
        ),
        CheckConstraint(
            "lowest_substantive_mark <= highest_substantive_mark",
            name="ck_australs_tournament_substantive_marks",
        ),
        CheckConstraint(
            "lowest_reply_mark <= highest_reply_mark",
            name="ck_australs_tournament_reply_marks",
        ),
        CheckConstraint(
            "lowest_substantive_mark < highest_substantive_mark "
            "OR lowest_reply_mark < highest_reply_mark",
            name="ck_australs_tournament_totals_can_differ",
        ),
        *(
            CheckConstraint(
                column(name).between(
                    australs.MarkingScale.limits.lowest,
                    australs.MarkingScale.limits.highest,
                ),
                name=f"ck_australs_tournament_{name}",
            )
            for name in (
                "lowest_substantive_mark",
                "highest_substantive_mark",
                "lowest_reply_mark",
                "highest_reply_mark",
            )
        ),
        CheckConstraint(
            "(most_teams_per_institution IS NULL) = (wins_to_replace IS NULL)",
            name="ck_australs_tournament_institution_cap",
        ),
        CheckConstraint(
            "most_teams_per_institution > 0",
            name="ck_australs_tournament_most_teams_per_institution",
        ),
        CheckConstraint(
            "wins_to_replace >= 0",
            name="ck_australs_tournament_wins_to_replace",
        ),
        CheckConstraint(
            "most_iron_person_rounds >= 0",
            name="ck_australs_tournament_most_iron_person_rounds",
        ),
        CheckConstraint(
            "most_missed_rounds >= 0",
            name="ck_australs_tournament_most_missed_rounds",
        ),
    )
    __mapper_args__ = frozendict(
        polymorphic_identity=Format.AUSTRALS,
        polymorphic_load="inline",
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_format: Mapped[Format] = mapped_column(Enum(Format))
    lowest_substantive_mark: Mapped[int]
    highest_substantive_mark: Mapped[int]
    substantive_mark_step: Mapped[MarkStep] = mapped_column(
        Enum(
            MarkStep,
            create_constraint=True,
            name="ck_australs_tournament_substantive_mark_step",
        ),
    )
    lowest_reply_mark: Mapped[int]
    highest_reply_mark: Mapped[int]
    reply_mark_step: Mapped[MarkStep] = mapped_column(
        Enum(
            MarkStep,
            create_constraint=True,
            name="ck_australs_tournament_reply_mark_step",
        ),
    )
    team_ranking: Mapped[australs.TeamRanking] = mapped_column(
        Enum(australs.TeamRanking, create_constraint=True),
    )
    pull_up: Mapped[australs.PullUp] = mapped_column(
        Enum(australs.PullUp, create_constraint=True),
    )
    most_teams_per_institution: Mapped[int | None]
    wins_to_replace: Mapped[int | None]
    most_iron_person_rounds: Mapped[int]
    most_missed_rounds: Mapped[int]

    @override
    def regulations(self) -> australs.Regulations:
        return australs.Regulations(
            marking=self._marking(),
            team_ranking=self.team_ranking,
            pull_up=self.pull_up,
            break_rule=self._break_rule(),
            most_iron_person_rounds=self.most_iron_person_rounds,
            most_missed_rounds=self.most_missed_rounds,
        )

    def _marking(self) -> australs.MarkingScale:
        return australs.MarkingScale(
            substantive=MarkRange(
                self.lowest_substantive_mark,
                self.highest_substantive_mark,
                self.substantive_mark_step,
            ),
            reply=MarkRange(
                self.lowest_reply_mark,
                self.highest_reply_mark,
                self.reply_mark_step,
            ),
        )

    def _break_rule(self) -> BreakRule:
        if self.most_teams_per_institution is None or self.wins_to_replace is None:
            return BestTeams()
        else:
            return InstitutionCap(
                most_teams=self.most_teams_per_institution,
                wins_to_replace=self.wins_to_replace,
            )

    @classmethod
    def from_regulations(cls, regulations: australs.Regulations) -> Self:
        model = cls()
        model._adopt(regulations)
        return model

    @override
    def change_regulations(self, regulations: Regulations, stage: Stage, /) -> None:
        if not isinstance(regulations, australs.Regulations):
            raise TabbitOtherFormatError
        self.regulations().check_change(regulations, stage)
        self._adopt(regulations)

    def _adopt(self, regulations: australs.Regulations) -> None:
        marking = regulations.marking
        self.lowest_substantive_mark = marking.substantive.lowest
        self.highest_substantive_mark = marking.substantive.highest
        self.substantive_mark_step = marking.substantive.step
        self.lowest_reply_mark = marking.reply.lowest
        self.highest_reply_mark = marking.reply.highest
        self.reply_mark_step = marking.reply.step
        self.team_ranking = regulations.team_ranking
        self.pull_up = regulations.pull_up
        self.most_iron_person_rounds = regulations.most_iron_person_rounds
        self.most_missed_rounds = regulations.most_missed_rounds
        match regulations.break_rule:
            case BestTeams():
                self.most_teams_per_institution = None
                self.wins_to_replace = None
            case InstitutionCap() as cap:
                self.most_teams_per_institution = cap.most_teams
                self.wins_to_replace = cap.wins_to_replace
            case _:  # pragma: no cover
                assert_never(regulations.break_rule)

    @override
    def to_preliminary(
        self,
        debate: Debate,
        schedule: DrawSchedule,
    ) -> australs.PreliminaryDebate:
        positions = debate.positions_drawn(Side)
        return australs.PreliminaryDebate(
            positions=positions,
            marking=self._marking(),
            outcome=_to_outcome(positions, debate),
        )

    @override
    def to_elimination(
        self,
        debate: Debate,
        break_debate: BreakDebate,
    ) -> australs.EliminationDebateBeforeToss | australs.EliminationDebate:
        places = debate.positions_drawn(BracketPlace)
        if debate.toss is None:
            match debate.result:
                case Ruling():
                    outcome = debate.result.to_domain()
                case None:
                    outcome = Undecided
                case _:  # pragma: no cover
                    raise TabbitResultKindError
            return australs.EliminationDebateBeforeToss(
                positions=places,
                outcome=outcome,
            )
        else:
            positions = positions_after_toss(places, Side, debate.toss.first_team_id)
            return australs.EliminationDebate(
                positions=positions,
                marking=self._marking(),
                outcome=_to_outcome(positions, debate),
            )

    @override
    def to_tab(
        self,
        entrants: Mapping[int, Entrant],
        rounds: Mapping[Round, Sequence[Debate]],
        schedule: DrawSchedule,
    ) -> australs.Tab:
        return australs.Tab(
            entrants=entrants,
            rounds=list_rounds(rounds, self.to_preliminary, schedule),
            regulations=self.regulations(),
        )


def _to_outcome(
    positions: TeamPositions[Side],
    debate: Debate,
) -> australs.PanelDecision | rulings.Ruling | Undecided:
    match debate.result:
        case AustralsPanelDecision():
            return debate.result.to_domain(positions)
        case Ruling():
            return debate.result.to_domain()
        case None:
            return Undecided
        case _:  # pragma: no cover
            raise TabbitResultKindError


@final
class AustralsPanelDecision(PanelDecision):
    """There is a casting vote, which is the chair's, only if the votes were level."""

    __mapper_args__ = frozendict(
        polymorphic_identity=ResultKind.AUSTRALS_PANEL_DECISION,
    )

    speeches: Mapped[list[AustralsSpeech]] = relationship(
        order_by="AustralsSpeech.sequence",
        lazy="raise",
    )
    iron_person_teams: Mapped[list[AustralsIronPersonTeam]] = relationship(lazy="raise")

    @classmethod
    def from_domain(
        cls,
        details: DebateDetails,
        decision: australs.PanelDecision,
    ) -> Self:
        model = cls(
            debate_id=details.id,
            round_kind=details.round.kind,
            format=Format.AUSTRALS,
        )
        by_judge = decision.ballot_set.ballots.by_judge
        ballots = model.record_panel(
            details.round.tournament_id,
            gave=by_judge.keys(),
            absent=[],
            casting_vote=decision.casting_vote,
        )
        for side in Side:
            team_id = details.teams[side].id
            speakers = decision.ballot_set.speakers.of(side)
            model.speeches += AustralsSpeech.from_team(
                team_id,
                speakers,
                [
                    AustralsMark.from_team(ballots[judge_id], ballot.marks.of(side))
                    for judge_id, ballot in by_judge.items()
                ],
            )
            if speakers.iron_person is not NotIronPerson:
                model.iron_person_teams.append(
                    AustralsIronPersonTeam(
                        team_id=team_id,
                        permission=speakers.iron_person,
                    ),
                )
        return model

    def to_domain(self, positions: TeamPositions[Side]) -> australs.PanelDecision:
        team_ids = [positions.team_ids[side] for side in Side]
        return australs.PanelDecision(
            ballot_set=australs.BallotSet(
                speakers=ByPosition.in_order(Side, map(self._speakers_of, team_ids)),
                ballots=self.to_ballots(
                    ByPosition.in_order(Side, map(self._marks_of, team_ids)),
                ),
            ),
            casting_vote=self.casting_vote,
        )

    def _speakers_of(self, team_id: int) -> australs.TeamSpeakers:
        first, second, third, reply = (
            speech.speaker_id for speech in self._speeches_of(team_id)
        )
        permissions = {team.team_id: team.permission for team in self.iron_person_teams}
        return australs.TeamSpeakers(
            substantive=(first, second, third),
            reply=reply,
            iron_person=permissions.get(team_id, NotIronPerson),
        )

    def _marks_of(self, team_id: int) -> dict[JudgeId, australs.TeamMarks]:
        first, second, third, reply = (
            {JudgeId(given.judge_id): Fraction(given.mark) for given in speech.marks}
            for speech in self._speeches_of(team_id)
        )
        return {
            judge_id: australs.TeamMarks(
                substantive=(first[judge_id], second[judge_id], third[judge_id]),
                reply=mark,
            )
            for judge_id, mark in reply.items()
        }

    def _speeches_of(self, team_id: int) -> list[AustralsSpeech]:
        return [speech for speech in self.speeches if speech.team_id == team_id]


@final
class AustralsIronPersonTeam(Base):
    """A team in an Australs debate where one speaker gave two main speeches."""

    __tablename__ = TableName.AUSTRALS_IRON_PERSON_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [
                f"{TableName.PANEL_DECISION}.debate_id",
                f"{TableName.PANEL_DECISION}.result_kind",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.AUSTRALS_PANEL_DECISION.name}'",
            name="ck_australs_iron_person_team_result_kind",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
    permission: Mapped[IronPersonPermission] = mapped_column(
        Enum(IronPersonPermission, create_constraint=True),
    )


@final
class AustralsSpeech(Base):
    """Who gave a speech in an Australs debate. A team's fourth speech is its reply."""

    __tablename__ = TableName.AUSTRALS_SPEECH
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [
                f"{TableName.PANEL_DECISION}.debate_id",
                f"{TableName.PANEL_DECISION}.result_kind",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.AUSTRALS_PANEL_DECISION.name}'",
            name="ck_australs_speech_result_kind",
        ),
        CheckConstraint("sequence BETWEEN 1 AND 4", name="ck_australs_speech_sequence"),
        Index("ix_australs_speech_team_id_speaker_id", "team_id", "speaker_id"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
    speaker_id: Mapped[int]

    marks: Mapped[list[AustralsMark]] = relationship(lazy="raise")

    @classmethod
    def from_team(
        cls,
        team_id: int,
        speakers: australs.TeamSpeakers,
        marks_by_judge: Collection[Sequence[AustralsMark]],
    ) -> list[Self]:
        """List a team's speeches. Each judge's marks are in speaking order."""
        speaker_ids = [*speakers.substantive, speakers.reply]
        marks_by_speech = zip(*marks_by_judge, strict=True)
        return [
            cls(
                team_id=team_id,
                sequence=sequence,
                speaker_id=speaker_id,
                marks=[*marks],
            )
            for sequence, (speaker_id, marks) in enumerate(
                zip(speaker_ids, marks_by_speech, strict=True),
                start=1,
            )
        ]


@final
class AustralsMark(Base):
    """What a judge gave a speech in an Australs debate.

    Marks go up in halves at the least, which floating-point numbers hold exactly. The
    tournament decides which ones a judge can give.
    """

    __tablename__ = TableName.AUSTRALS_MARK
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id", "sequence"],
            [
                f"{TableName.AUSTRALS_SPEECH}.debate_id",
                f"{TableName.AUSTRALS_SPEECH}.team_id",
                f"{TableName.AUSTRALS_SPEECH}.sequence",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [f"{TableName.BALLOT}.debate_id", f"{TableName.BALLOT}.judge_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            is_allowed(column("mark", Float), australs.MarkingScale.limits),
            name="ck_australs_mark_allowed",
        ),
        Index("ix_australs_mark_debate_id_judge_id", "debate_id", "judge_id"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    mark: Mapped[float]

    ballot: Mapped[Ballot] = relationship(lazy="raise", overlaps="marks")

    @classmethod
    def from_team(cls, ballot: Ballot, marks: australs.TeamMarks) -> list[Self]:
        return [
            cls(ballot=ballot, mark=float(mark))
            for mark in (*marks.substantive, marks.reply)
        ]
