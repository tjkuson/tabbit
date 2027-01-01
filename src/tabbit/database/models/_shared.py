# SQLAlchemy's ORM constructors return Any-parameterised types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""Tournaments, and what they have in every format."""

import abc
from collections.abc import Callable
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Self
from typing import final
from typing import override

from sqlalchemy import CheckConstraint
from sqlalchemy import Column
from sqlalchemy import ColumnElement
from sqlalchemy import Enum
from sqlalchemy import ForeignKey
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy import Index
from sqlalchemy import Integer
from sqlalchemy import ScalarSelect
from sqlalchemy import SQLColumnExpression
from sqlalchemy import UniqueConstraint
from sqlalchemy import and_
from sqlalchemy import cast
from sqlalchemy import column
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy import table
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import column_property
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import ConflictPartyTypes
from tabbit.database.enums import FeedbackGiver
from tabbit.database.enums import TableName
from tabbit.database.models._base import Base
from tabbit.database.schemas.break_category import BreakCategory as BreakCategorySchema
from tabbit.database.schemas.breaks import BreakDebate as BreakDebateSchema
from tabbit.database.schemas.conflict import ConflictParties
from tabbit.database.schemas.conflict import JudgeAndInstitution
from tabbit.database.schemas.conflict import JudgeAndJudge
from tabbit.database.schemas.conflict import JudgeAndSpeaker
from tabbit.database.schemas.conflict import (
    JudgeInstitutionConflict as JudgeInstitutionConflictSchema,
)
from tabbit.database.schemas.conflict import (
    JudgeSpeakerConflict as JudgeSpeakerConflictSchema,
)
from tabbit.database.schemas.conflict import RecordedConflict as RecordedConflictSchema
from tabbit.database.schemas.conflict import SpeakerAndInstitution
from tabbit.database.schemas.conflict import (
    SpeakerInstitutionConflict as SpeakerInstitutionConflictSchema,
)
from tabbit.database.schemas.conflict_kind import ConflictKind as ConflictKindSchema
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.debate import NotInBreak
from tabbit.database.schemas.institution import Institution as InstitutionSchema
from tabbit.database.schemas.judge import Judge as JudgeSchema
from tabbit.database.schemas.judge import JudgeDetails
from tabbit.database.schemas.judge import JudgeJudgeConflict as JudgeJudgeConflictSchema
from tabbit.database.schemas.judge import ScoreChange
from tabbit.database.schemas.motion import Motion as MotionSchema
from tabbit.database.schemas.room import Room as RoomSchema
from tabbit.database.schemas.round import Round as RoundSchema
from tabbit.database.schemas.speaker import Speaker as SpeakerSchema
from tabbit.database.schemas.tag import Tag as TagSchema
from tabbit.database.schemas.team import Team as TeamSchema
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament as TournamentSchema
from tabbit.debating import breaks
from tabbit.debating import feedback
from tabbit.debating import formats
from tabbit.debating import judges
from tabbit.debating import rulings
from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.ballots import TeamMarks
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.breaks import Speakers
from tabbit.debating.elimination import Bracket
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.formats import Ballots
from tabbit.debating.formats import Format
from tabbit.debating.formats import Regulations
from tabbit.debating.formats import ResultKind
from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.marks import MarkRange
from tabbit.debating.panels import Attendance
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import OpposedSide
from tabbit.debating.positions import TeamPositions
from tabbit.debating.regulations import Stage
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import RoundKind
from tabbit.debating.teams import Entrant
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TeamKind
from tabbit.debating.teams import institution_of_most


class Tournament(Base):
    __tablename__ = TableName.TOURNAMENT
    __table_args__ = (
        UniqueConstraint("slug", name="uq_tournament_slug"),
        UniqueConstraint("id", "format", name="uq_tournament_id_format"),
        CheckConstraint(
            "slug <> '' AND slug NOT GLOB '*[^a-z0-9]*'",
            name="ck_tournament_slug",
        ),
        {"sqlite_autoincrement": True},
    )
    __mapper_args__ = frozendict(polymorphic_on="format", polymorphic_abstract=True)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    slug: Mapped[str]
    format: Mapped[Format] = mapped_column(Enum(Format, create_constraint=True))
    same_institution_rule: Mapped[SameInstitutionRule] = mapped_column(
        Enum(SameInstitutionRule, create_constraint=True),
    )
    panel_institution_rule: Mapped[PanelInstitutionRule] = mapped_column(
        Enum(PanelInstitutionRule, create_constraint=True),
    )
    feedback_from_teams: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_teams",
        ),
    )
    feedback_from_chair_on_panellist: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_chair_on_panellist",
        ),
    )
    feedback_from_chair_on_trainee: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_chair_on_trainee",
        ),
    )
    feedback_from_panellist_on_chair: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_panellist_on_chair",
        ),
    )
    feedback_from_panellist_on_panellist: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_panellist_on_panellist",
        ),
    )
    feedback_from_panellist_on_trainee: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_panellist_on_trainee",
        ),
    )
    feedback_from_trainee_on_chair: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_trainee_on_chair",
        ),
    )
    feedback_from_trainee_on_panellist: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_trainee_on_panellist",
        ),
    )
    feedback_from_trainee_on_trainee: Mapped[Expectation] = mapped_column(
        Enum(
            Expectation,
            create_constraint=True,
            name="ck_tournament_feedback_from_trainee_on_trainee",
        ),
    )

    def to_schema(self) -> TournamentSchema:
        return TournamentSchema(
            id=self.id,
            name=self.name,
            abbreviation=self.abbreviation,
            slug=self.slug,
            format=self.format,
            same_institution_rule=self.same_institution_rule,
            panel_institution_rule=self.panel_institution_rule,
            feedback_expectations=self.feedback_expectations(),
            regulations=self.regulations(),
        )

    @abc.abstractmethod
    def regulations(self) -> Regulations: ...

    @abc.abstractmethod
    def change_regulations(self, regulations: Regulations, stage: Stage, /) -> None:
        """Have the tournament go on by other regulations.

        Raises:
            TabbitOtherFormatError: If they are for another format.
            TabbitDrawMethodInUseError: If some preliminary rounds are drawn, and the
                others would be drawn in another way.
            TabbitGivenMarksNotAllowedError: If judges have given marks that would not
                be on the scale.
            TabbitBallotCountInUseError: If an elimination round is drawn, from teams
                that were ranked by how ballots are counted now.
            TabbitBreakRuleInUseError: If an elimination round is drawn, from teams
                that broke by the current rule.
        """

    @abc.abstractmethod
    def to_preliminary(
        self,
        debate: Debate,
        schedule: DrawSchedule,
    ) -> formats.PreliminaryDebate:
        """Convert a preliminary debate that was loaded with its result.

        How the tournament draws its rounds can decide what a forfeit is worth.
        """

    @abc.abstractmethod
    def to_elimination(
        self,
        debate: Debate,
        break_debate: BreakDebate,
    ) -> formats.EliminationDebate:
        """Convert an elimination debate that was loaded with its result."""

    @abc.abstractmethod
    def to_tab(
        self,
        entrants: Mapping[int, Entrant],
        rounds: Mapping[Round, Sequence[Debate]],
        schedule: DrawSchedule,
    ) -> formats.Tab:
        """Convert the preliminary rounds, in order, with the debates of each."""

    def feedback_expectations(self) -> FeedbackExpectations:
        return FeedbackExpectations(
            from_teams=self.feedback_from_teams,
            chair_on_panellist=self.feedback_from_chair_on_panellist,
            chair_on_trainee=self.feedback_from_chair_on_trainee,
            panellist_on_chair=self.feedback_from_panellist_on_chair,
            panellist_on_panellist=self.feedback_from_panellist_on_panellist,
            panellist_on_trainee=self.feedback_from_panellist_on_trainee,
            trainee_on_chair=self.feedback_from_trainee_on_chair,
            trainee_on_panellist=self.feedback_from_trainee_on_panellist,
            trainee_on_trainee=self.feedback_from_trainee_on_trainee,
        )

    def set_feedback_expectations(self, expectations: FeedbackExpectations) -> None:
        self.feedback_from_teams = expectations.from_teams
        self.feedback_from_chair_on_panellist = expectations.chair_on_panellist
        self.feedback_from_chair_on_trainee = expectations.chair_on_trainee
        self.feedback_from_panellist_on_chair = expectations.panellist_on_chair
        self.feedback_from_panellist_on_panellist = expectations.panellist_on_panellist
        self.feedback_from_panellist_on_trainee = expectations.panellist_on_trainee
        self.feedback_from_trainee_on_chair = expectations.trainee_on_chair
        self.feedback_from_trainee_on_panellist = expectations.trainee_on_panellist
        self.feedback_from_trainee_on_trainee = expectations.trainee_on_trainee


@final
class TournamentStart(Base):
    """How many teams a tournament started with, which some rules go by.

    It counts the competing teams when the first draw was made, without any that had
    withdrawn from Round 1. If that draw is deleted, the next first draw counts them
    again.
    """

    __tablename__ = TableName.TOURNAMENT_START
    __table_args__ = (
        CheckConstraint("team_count >= 0", name="ck_tournament_start_team_count"),
    )

    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
        primary_key=True,
    )
    team_count: Mapped[int]


@final
class Institution(Base):
    """Where speakers and judges are from.

    The name key stops a tournament from having two institutions for one union, which
    would hide the conflicts between its members.
    """

    __tablename__ = TableName.INSTITUTION
    __table_args__ = (
        UniqueConstraint(
            "tournament_id",
            "name_key",
            name="uq_institution_tournament_name_key",
        ),
        UniqueConstraint("tournament_id", "id", name="uq_institution_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    name_key: Mapped[str]

    def to_schema(self) -> InstitutionSchema:
        return InstitutionSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
        )


@final
class Team(Base):
    __tablename__ = TableName.TEAM
    __table_args__ = (
        UniqueConstraint("tournament_id", "name", name="uq_team_tournament_name"),
        UniqueConstraint("tournament_id", "id", name="uq_team_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    kind: Mapped[TeamKind] = mapped_column(Enum(TeamKind, create_constraint=True))
    seeding_group: Mapped[SeedingGroup] = mapped_column(
        Enum(SeedingGroup, create_constraint=True),
    )

    speakers: Mapped[list[Speaker]] = relationship(order_by="Speaker.id", lazy="raise")

    def to_schema(self) -> TeamSchema:
        return TeamSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            abbreviation=self.abbreviation,
            kind=self.kind,
            seeding_group=self.seeding_group,
        )

    def to_details(self) -> TeamDetails:
        return TeamDetails(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            abbreviation=self.abbreviation,
            kind=self.kind,
            seeding_group=self.seeding_group,
            speakers=[speaker.to_schema() for speaker in self.speakers],
        )

    def to_entrant(self) -> Entrant:
        return Entrant(
            seeding_group=self.seeding_group,
            institution_id=institution_of_most(
                [speaker.institution_id for speaker in self.speakers],
            ),
        )


@final
class Speaker(Base):
    """A member of a team, who can be from a different institution to the others."""

    __tablename__ = TableName.SPEAKER
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
        ),
        UniqueConstraint("team_id", "id", name="uq_speaker_team_id"),
        UniqueConstraint("tournament_id", "id", name="uq_speaker_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
    team_id: Mapped[int]
    institution_id: Mapped[int | None] = mapped_column(index=True)
    name: Mapped[str]

    team: Mapped[Team] = relationship(lazy="raise", viewonly=True)
    institution_conflicts: Mapped[list[SpeakerInstitutionConflict]] = relationship(
        order_by=(
            "SpeakerInstitutionConflict.institution_id, "
            "SpeakerInstitutionConflict.kind_id"
        ),
        lazy="raise",
        viewonly=True,
    )
    tags: Mapped[list[SpeakerTag]] = relationship(
        cascade="all, delete-orphan",
        lazy="raise",
        passive_deletes=True,
    )

    def to_schema(self) -> SpeakerSchema:
        return SpeakerSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            team_id=self.team_id,
            institution_id=self.institution_id,
            name=self.name,
            tag_ids=frozenset(tag.tag_id for tag in self.tags),
        )

    def to_domain(self) -> judges.Speaker:
        return judges.Speaker(
            id=self.id,
            team_id=self.team_id,
            institution_id=self.institution_id,
            institution_conflicts={
                conflict.to_domain(): conflict.kind.level
                for conflict in self.institution_conflicts
            },
        )


@final
class Judge(Base):
    __tablename__ = TableName.JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
        ),
        UniqueConstraint("tournament_id", "id", name="uq_judge_tournament_id"),
        CheckConstraint(
            f"base_score IN {tuple(JUDGE_SCORES)}",
            name="ck_judge_base_score",
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    institution_id: Mapped[int | None] = mapped_column(index=True)
    name: Mapped[str]
    highest_role: Mapped[JudgeRole] = mapped_column(
        Enum(JudgeRole, create_constraint=True),
    )
    base_score: Mapped[int]

    institution: Mapped[Institution | None] = relationship(lazy="raise", viewonly=True)
    institution_conflicts: Mapped[list[JudgeInstitutionConflict]] = relationship(
        foreign_keys="JudgeInstitutionConflict.judge_id",
        order_by=(
            "JudgeInstitutionConflict.institution_id, JudgeInstitutionConflict.kind_id"
        ),
        lazy="raise",
        viewonly=True,
    )
    speaker_conflicts: Mapped[list[JudgeSpeakerConflict]] = relationship(
        foreign_keys="JudgeSpeakerConflict.judge_id",
        order_by="JudgeSpeakerConflict.speaker_id, JudgeSpeakerConflict.kind_id",
        lazy="raise",
        viewonly=True,
    )
    judge_conflicts_as_first: Mapped[list[JudgeJudgeConflict]] = relationship(
        foreign_keys="JudgeJudgeConflict.first_judge_id",
        order_by="JudgeJudgeConflict.second_judge_id, JudgeJudgeConflict.kind_id",
        lazy="raise",
        viewonly=True,
    )
    judge_conflicts_as_second: Mapped[list[JudgeJudgeConflict]] = relationship(
        foreign_keys="JudgeJudgeConflict.second_judge_id",
        order_by="JudgeJudgeConflict.first_judge_id, JudgeJudgeConflict.kind_id",
        lazy="raise",
        viewonly=True,
    )

    def to_schema(self) -> JudgeSchema:
        return JudgeSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            institution_id=self.institution_id,
            name=self.name,
            highest_role=self.highest_role,
            base_score=self.base_score,
        )

    def to_details(self) -> JudgeDetails:
        return JudgeDetails(
            id=self.id,
            tournament_id=self.tournament_id,
            institution=(
                None if self.institution is None else self.institution.to_schema()
            ),
            name=self.name,
            highest_role=self.highest_role,
            base_score=self.base_score,
            institution_conflicts=[
                conflict.to_details() for conflict in self.institution_conflicts
            ],
            speaker_conflicts=[
                conflict.to_details() for conflict in self.speaker_conflicts
            ],
            judge_conflicts=[
                *(
                    conflict.to_details(conflict.first_judge)
                    for conflict in self.judge_conflicts_as_second
                ),
                *(
                    conflict.to_details(conflict.second_judge)
                    for conflict in self.judge_conflicts_as_first
                ),
            ],
        )

    def to_domain(self) -> judges.Judge:
        return judges.Judge(
            id=JudgeId(self.id),
            institution_id=self.institution_id,
            institution_conflicts={
                conflict.to_domain(): conflict.kind.level
                for conflict in self.institution_conflicts
            },
            speaker_conflicts={
                (conflict.speaker_id, conflict.to_domain()): conflict.kind.level
                for conflict in self.speaker_conflicts
            },
        )


@final
class ConflictKind(Base):
    __tablename__ = TableName.CONFLICT_KIND
    __table_args__ = (
        UniqueConstraint(
            "tournament_id",
            "name",
            name="uq_conflict_kind_tournament_name",
        ),
        UniqueConstraint("tournament_id", "id", name="uq_conflict_kind_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )

    def to_schema(self) -> ConflictKindSchema:
        return ConflictKindSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            level=self.level,
        )


def _is_between(*parties: str) -> ColumnElement[bool]:
    """Say whether a recorded conflict gives these parties and no others."""
    return and_(
        *(
            column(party).is_not(None) if party in parties else column(party).is_(None)
            for party in (
                "judge_id",
                "institution_id",
                "speaker_id",
                "first_judge_id",
                "second_judge_id",
            )
        ),
    )


class RecordedConflict(Base):
    """A conflict of some kind between two parties, which its class says."""

    __tablename__ = TableName.RECORDED_CONFLICT
    __table_args__ = (
        Column("judge_id", Integer),
        Column("institution_id", Integer, index=True),
        Column("speaker_id", Integer),
        Column("first_judge_id", Integer),
        Column("second_judge_id", Integer, index=True),
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "speaker_id"],
            [f"{TableName.SPEAKER}.tournament_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "first_judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "second_judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "kind_id"],
            [
                f"{TableName.CONFLICT_KIND}.tournament_id",
                f"{TableName.CONFLICT_KIND}.id",
            ],
        ),
        UniqueConstraint(
            "judge_id",
            "institution_id",
            "kind_id",
            name="uq_recorded_conflict_judge_institution_kind",
        ),
        UniqueConstraint(
            "judge_id",
            "speaker_id",
            "kind_id",
            name="uq_recorded_conflict_judge_speaker_kind",
        ),
        UniqueConstraint(
            "speaker_id",
            "institution_id",
            "kind_id",
            name="uq_recorded_conflict_speaker_institution_kind",
        ),
        UniqueConstraint(
            "first_judge_id",
            "second_judge_id",
            "kind_id",
            name="uq_recorded_conflict_judges_kind",
        ),
        CheckConstraint(
            or_(
                and_(
                    column("party_types")
                    == ConflictPartyTypes.JUDGE_AND_INSTITUTION.name,
                    _is_between("judge_id", "institution_id"),
                ),
                and_(
                    column("party_types") == ConflictPartyTypes.JUDGE_AND_SPEAKER.name,
                    _is_between("judge_id", "speaker_id"),
                ),
                and_(
                    column("party_types")
                    == ConflictPartyTypes.SPEAKER_AND_INSTITUTION.name,
                    _is_between("speaker_id", "institution_id"),
                ),
                and_(
                    column("party_types") == ConflictPartyTypes.JUDGE_AND_JUDGE.name,
                    _is_between("first_judge_id", "second_judge_id"),
                ),
            ),
            name="ck_recorded_conflict_party_types",
        ),
        CheckConstraint(
            "first_judge_id < second_judge_id",
            name="ck_recorded_conflict_judge_order",
        ),
        {"sqlite_autoincrement": True},
    )
    __mapper_args__ = frozendict(
        polymorphic_on="party_types", polymorphic_abstract=True
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
    party_types: Mapped[ConflictPartyTypes] = mapped_column(Enum(ConflictPartyTypes))
    kind_id: Mapped[int] = mapped_column(index=True)

    kind: Mapped[ConflictKind] = relationship(lazy="raise", viewonly=True)

    def to_schema(self) -> RecordedConflictSchema:
        return RecordedConflictSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            kind_id=self.kind_id,
            between=self.between(),
        )

    @abc.abstractmethod
    def between(self) -> ConflictParties: ...


@final
class JudgeInstitutionConflict(RecordedConflict):
    __mapper_args__ = frozendict(
        polymorphic_identity=ConflictPartyTypes.JUDGE_AND_INSTITUTION,
    )

    judge_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )
    institution_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )

    institution: Mapped[Institution] = relationship(
        foreign_keys=[institution_id],
        lazy="raise",
        viewonly=True,
    )

    def to_details(self) -> JudgeInstitutionConflictSchema:
        return JudgeInstitutionConflictSchema(
            id=self.id,
            institution=self.institution.to_schema(),
            kind=self.kind.to_schema(),
        )

    @override
    def between(self) -> JudgeAndInstitution:
        return JudgeAndInstitution(
            judge_id=self.judge_id,
            institution_id=self.institution_id,
        )

    def to_domain(self) -> judges.JudgeInstitutionConflict:
        return judges.JudgeInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )


@final
class JudgeSpeakerConflict(RecordedConflict):
    __mapper_args__ = frozendict(
        polymorphic_identity=ConflictPartyTypes.JUDGE_AND_SPEAKER,
    )

    judge_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )
    speaker_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )

    speaker: Mapped[Speaker] = relationship(
        foreign_keys=[speaker_id],
        lazy="raise",
        viewonly=True,
    )

    def to_details(self) -> JudgeSpeakerConflictSchema:
        return JudgeSpeakerConflictSchema(
            id=self.id,
            speaker=self.speaker.to_schema(),
            team=self.speaker.team.to_schema(),
            kind=self.kind.to_schema(),
        )

    @override
    def between(self) -> JudgeAndSpeaker:
        return JudgeAndSpeaker(judge_id=self.judge_id, speaker_id=self.speaker_id)

    def to_domain(self) -> judges.JudgeSpeakerConflict:
        return judges.JudgeSpeakerConflict(kind_id=self.kind_id)


@final
class SpeakerInstitutionConflict(RecordedConflict):
    __mapper_args__ = frozendict(
        polymorphic_identity=ConflictPartyTypes.SPEAKER_AND_INSTITUTION,
    )

    speaker_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )
    institution_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )

    institution: Mapped[Institution] = relationship(
        foreign_keys=[institution_id],
        lazy="raise",
        viewonly=True,
    )

    def to_details(self) -> SpeakerInstitutionConflictSchema:
        return SpeakerInstitutionConflictSchema(
            id=self.id,
            institution=self.institution.to_schema(),
            kind=self.kind.to_schema(),
        )

    @override
    def between(self) -> SpeakerAndInstitution:
        return SpeakerAndInstitution(
            speaker_id=self.speaker_id,
            institution_id=self.institution_id,
        )

    def to_domain(self) -> judges.SpeakerInstitutionConflict:
        return judges.SpeakerInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )


@final
class JudgeJudgeConflict(RecordedConflict):
    __mapper_args__ = frozendict(
        polymorphic_identity=ConflictPartyTypes.JUDGE_AND_JUDGE
    )

    first_judge_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )
    second_judge_id: Mapped[int] = mapped_column(
        use_existing_column=True,
        nullable=True,
    )

    first_judge: Mapped[Judge] = relationship(
        foreign_keys=[first_judge_id],
        lazy="raise",
        viewonly=True,
    )
    second_judge: Mapped[Judge] = relationship(
        foreign_keys=[second_judge_id],
        lazy="raise",
        viewonly=True,
    )

    def to_details(self, other_judge: Judge) -> JudgeJudgeConflictSchema:
        return JudgeJudgeConflictSchema(
            id=self.id,
            judge=other_judge.to_schema(),
            kind=self.kind.to_schema(),
        )

    @override
    def between(self) -> JudgeAndJudge:
        return JudgeAndJudge(frozenset({self.first_judge_id, self.second_judge_id}))

    def to_domain(self) -> judges.JudgeJudgeConflict:
        return judges.JudgeJudgeConflict(kind_id=self.kind_id)


@final
class Room(Base):
    """A room with a lower sequence is used before one with a higher sequence."""

    __tablename__ = TableName.ROOM
    __table_args__ = (
        UniqueConstraint("tournament_id", "name", name="uq_room_tournament_name"),
        UniqueConstraint(
            "tournament_id",
            "sequence",
            name="uq_room_tournament_sequence",
        ),
        UniqueConstraint("tournament_id", "id", name="uq_room_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    sequence: Mapped[int]

    def to_schema(self) -> RoomSchema:
        return RoomSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
        )


def _count_rounds_before(
    tournament_id: SQLColumnExpression[int],
    kind: SQLColumnExpression[RoundKind],
    sequence: SQLColumnExpression[int],
) -> ScalarSelect[int]:
    rounds = table(
        TableName.ROUND,
        column("tournament_id"),
        column("kind"),
        column("sequence"),
    ).alias()
    return (
        select(func.count())
        .select_from(rounds)
        .where(
            rounds.c.tournament_id == tournament_id,
            rounds.c.kind == kind,
            rounds.c.sequence < sequence,
        )
        .correlate_except(rounds)
        .scalar_subquery()
    )


def _is_final(
    round_id: SQLColumnExpression[int],
    sequence: SQLColumnExpression[int],
) -> ColumnElement[bool]:
    """Say whether a round is the last one of each break category that it is in."""
    break_rounds = table(
        TableName.BREAK_ROUND,
        column("break_category_id"),
        column("round_id"),
    )
    rounds = table(TableName.ROUND, column("id"), column("sequence")).alias()
    this = break_rounds.alias()
    later = break_rounds.alias()
    is_in_break = exists().where(this.c.round_id == round_id).correlate_except(this)
    has_later_round = (
        exists()
        .where(
            this.c.round_id == round_id,
            later.c.break_category_id == this.c.break_category_id,
            rounds.c.id == later.c.round_id,
            rounds.c.sequence > sequence,
        )
        .correlate_except(this, later, rounds)
    )
    return and_(is_in_break, ~has_later_round)


@final
class Round(Base):
    __tablename__ = TableName.ROUND
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "format"],
            [f"{TableName.TOURNAMENT}.id", f"{TableName.TOURNAMENT}.format"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "tournament_id",
            "kind",
            "sequence",
            name="uq_round_tournament_kind_sequence",
        ),
        UniqueConstraint("tournament_id", "id", name="uq_round_tournament_id"),
        UniqueConstraint(
            "tournament_id",
            "id",
            "kind",
            name="uq_round_tournament_id_kind",
        ),
        UniqueConstraint(
            "tournament_id",
            "id",
            "kind",
            "format",
            name="uq_round_tournament_id_kind_format",
        ),
        CheckConstraint(
            and_(
                column("smallest_panel") >= 1,
                or_(
                    *(
                        and_(
                            column("format") == format_.name,
                            (column("smallest_panel", Integer) - 1)
                            % format_.rules.panel_sizes.step
                            == 0,
                        )
                        for format_ in Format
                    ),
                ),
            ),
            name="ck_round_smallest_panel",
        ),
        CheckConstraint(
            or_(
                column("preparation_choice") != PreparationChoice.PREPARED.name,
                *(
                    column("format") == format_.name
                    for format_ in Format
                    if format_.rules.has_prepared_rounds
                ),
            ),
            name="ck_round_preparation_choice_format",
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column()
    format: Mapped[Format] = mapped_column(Enum(Format))
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    sequence: Mapped[int] = mapped_column()
    kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind, create_constraint=True))
    adjudication: Mapped[Adjudication] = mapped_column(
        Enum(Adjudication, create_constraint=True),
    )
    preparation_choice: Mapped[PreparationChoice] = mapped_column(
        Enum(PreparationChoice, create_constraint=True),
    )
    smallest_panel: Mapped[int]
    rounds_before: Mapped[int] = column_property(
        _count_rounds_before(tournament_id.column, kind.column, sequence.column),
    )
    is_final: Mapped[bool] = column_property(_is_final(id.column, sequence.column))

    tournament: Mapped[Tournament] = relationship(lazy="raise", viewonly=True)

    @property
    def preparation(self) -> Preparation:
        return self.format.rules.preparation_of(
            self.preparation_choice,
            self.kind,
            rounds_before=self.rounds_before,
            is_final=self.is_final,
        )

    def to_schema(self) -> RoundSchema:
        return RoundSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            sequence=self.sequence,
            name=self.name,
            abbreviation=self.abbreviation,
            format=self.format,
            kind=self.kind,
            adjudication=self.adjudication,
            preparation_choice=self.preparation_choice,
            preparation=self.preparation,
            smallest_panel=self.smallest_panel,
        )


@final
class UnavailableTeam(Base):
    __tablename__ = TableName.UNAVAILABLE_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id", "round_kind"],
            [
                f"{TableName.ROUND}.tournament_id",
                f"{TableName.ROUND}.id",
                f"{TableName.ROUND}.kind",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"round_kind = '{RoundKind.PRELIMINARY.name}'",
            name="ck_unavailable_team_round_kind",
        ),
    )

    round_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]
    round_kind: Mapped[RoundKind] = mapped_column(
        Enum(RoundKind, create_constraint=True),
    )


@final
class TeamWithdrawal(Base):
    """The first round that a team misses, once it has withdrawn from a tournament.

    It is not in the draw for that round or any later preliminary round. If the format
    has forfeits, a debate that was already drawn for it is one.
    """

    __tablename__ = TableName.TEAM_WITHDRAWAL
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id", "round_kind"],
            [
                f"{TableName.ROUND}.tournament_id",
                f"{TableName.ROUND}.id",
                f"{TableName.ROUND}.kind",
            ],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"round_kind = '{RoundKind.PRELIMINARY.name}'",
            name="ck_team_withdrawal_round_kind",
        ),
    )

    team_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(index=True)
    tournament_id: Mapped[int]
    round_kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind))


def is_withdrawn_from(
    team_id: SQLColumnExpression[int],
    round_id: SQLColumnExpression[int],
) -> ColumnElement[bool]:
    """Say whether a team has withdrawn by the time of a preliminary round."""
    rounds = Base.metadata.tables[TableName.ROUND]
    first_missed = rounds.alias()
    this_round = rounds.alias()
    return (
        exists()
        .where(
            TeamWithdrawal.team_id == team_id,
            first_missed.c.id == TeamWithdrawal.round_id,
            this_round.c.id == round_id,
            this_round.c.kind == RoundKind.PRELIMINARY,
            this_round.c.sequence >= first_missed.c.sequence,
        )
        .correlate_except(TeamWithdrawal, first_missed, this_round)
    )


@final
class UnavailableRoom(Base):
    __tablename__ = TableName.UNAVAILABLE_ROOM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "room_id"],
            [f"{TableName.ROOM}.tournament_id", f"{TableName.ROOM}.id"],
            ondelete="CASCADE",
        ),
    )

    round_id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]


@final
class UnavailableJudge(Base):
    __tablename__ = TableName.UNAVAILABLE_JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
    )

    round_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]


@final
class Motion(Base):
    __tablename__ = TableName.MOTION
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.ROUND}.id", ondelete="CASCADE"),
        index=True,
    )
    text: Mapped[str]
    infoslide: Mapped[str | None]

    def to_schema(self) -> MotionSchema:
        return MotionSchema(
            id=self.id,
            round_id=self.round_id,
            text=self.text,
            infoslide=self.infoslide,
        )


@final
class Tag(Base):
    __tablename__ = TableName.TAG
    __table_args__ = (
        UniqueConstraint("tournament_id", "name", name="uq_tag_tournament_name"),
        UniqueConstraint("tournament_id", "id", name="uq_tag_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]

    def to_schema(self) -> TagSchema:
        return TagSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
        )


@final
class Debate(Base):
    __tablename__ = TableName.DEBATE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id", "round_kind", "format"],
            [
                f"{TableName.ROUND}.tournament_id",
                f"{TableName.ROUND}.id",
                f"{TableName.ROUND}.kind",
                f"{TableName.ROUND}.format",
            ],
            ondelete="CASCADE",
        ),
        UniqueConstraint("tournament_id", "id", name="uq_debate_tournament_id"),
        UniqueConstraint("round_id", "id", name="uq_debate_round_id"),
        UniqueConstraint(
            "id",
            "format",
            "round_kind",
            name="uq_debate_id_format_round_kind",
        ),
        CheckConstraint("revision >= 0", name="ck_debate_revision"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
    round_id: Mapped[int]
    round_kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind))
    format: Mapped[Format] = mapped_column(Enum(Format))
    revision: Mapped[int]

    round: Mapped[Round] = relationship(lazy="raise")
    debate_room: Mapped[DebateRoom] = relationship(lazy="raise")
    teams: Mapped[list[DebateTeam]] = relationship(lazy="raise")
    judges: Mapped[list[DebateJudge]] = relationship(
        order_by="DebateJudge.judge_id",
        lazy="raise",
        viewonly=True,
    )
    toss: Mapped[Toss | None] = relationship(lazy="raise", viewonly=True)
    break_debate: Mapped[BreakDebate | None] = relationship(lazy="raise")
    result: Mapped[DebateResult | None] = relationship(lazy="raise", viewonly=True)

    def to_details(self, debate: formats.Debate) -> DebateDetails:
        teams = {team.team_id: team.team.to_details() for team in self.teams}
        return DebateDetails(
            id=self.id,
            round=self.round.to_schema(),
            room=self.debate_room.room.to_schema(),
            teams={
                position: teams[team_id]
                for position, team_id in debate.positions.team_ids.items()
            },
            judge_roles={JudgeId(judge.judge_id): judge.role for judge in self.judges},
            debate=debate,
            break_debate=(
                NotInBreak
                if self.break_debate is None
                else self.break_debate.to_schema()
            ),
            revision=self.revision,
        )

    @classmethod
    def from_draw[P: formats.AnyPosition](
        cls,
        round_model: Round,
        room_id: int,
        positions: TeamPositions[P],
        break_debate: BreakDebate | None,
    ) -> Debate:
        return cls(
            tournament_id=round_model.tournament_id,
            round_id=round_model.id,
            round_kind=round_model.kind,
            format=round_model.format,
            revision=0,
            debate_room=DebateRoom(
                tournament_id=round_model.tournament_id,
                room_id=room_id,
            ),
            teams=[
                DebateTeam(
                    tournament_id=round_model.tournament_id,
                    team_id=team_id,
                    position=DebatePosition(
                        position_name=position.name,
                        round_kind=round_model.kind,
                        format=round_model.format,
                    ),
                )
                for position, team_id in positions.team_ids.items()
            ],
            break_debate=break_debate,
            toss=None,
        )

    def withdrawn(self) -> frozenset[int]:
        return frozenset(team.team_id for team in self.teams if team.has_withdrawn)

    def positions_drawn[P: formats.AnyPosition](
        self, kind: type[P]
    ) -> TeamPositions[P]:
        by_name = {team.position.position_name: team.team_id for team in self.teams}
        return TeamPositions.in_order(
            kind,
            [by_name[position.name] for position in kind],
        )


def list_rounds[Converted](
    rounds: Mapping[Round, Sequence[Debate]],
    to_preliminary: Callable[[Debate, DrawSchedule], Converted],
    schedule: DrawSchedule,
) -> list[PreliminaryRound[Converted]]:
    """Convert preliminary rounds, in order, with the debates of each."""
    return [
        PreliminaryRound(
            id=round_.id,
            preparation=round_.preparation,
            debates={
                DebateId(debate.id): to_preliminary(debate, schedule)
                for debate in debates
            },
        )
        for round_, debates in rounds.items()
    ]


def is_allowed(mark: ColumnElement[float], range_: MarkRange) -> ColumnElement[bool]:
    """Check a mark that a table keeps, down to the half marks that any range has."""
    return and_(
        mark.between(range_.lowest, range_.highest),
        mark * 2 == cast(mark * 2, Integer),
    )


def is_forfeit() -> ColumnElement[bool]:
    """Say whether a team withdrew before a debate, in a query that has the debate."""
    return Debate.teams.any(DebateTeam.has_withdrawn)


def is_decided() -> ColumnElement[bool]:
    """Say whether a debate is over or a forfeit, in a query that has the debate."""
    return or_(Debate.result.has(), is_forfeit())


def _is_called_off() -> ColumnElement[bool]:
    """Say whether a team missed a debate, in a query that has the debate."""
    absences = [kind for kind in ResultKind if kind.is_absence]
    return or_(is_forfeit(), Debate.result.has(DebateResult.kind.in_(absences)))


def is_judged() -> ColumnElement[bool]:
    """Say whether a panel decided a debate, in a query that has the debate."""
    return or_(
        _has_result_with(Ballots.WHOLE_PANEL),
        _has_result_with(Ballots.EACH_JUDGE),
    )


def is_judge_taking_part(seat: type[DebateJudge]) -> ColumnElement[bool]:
    """Say whether a judge judges the debate that they are on, in a query with both.

    Until the debate has a result, everybody on it does. After that, where each judge
    gives a ballot, those who gave one did, and so did those who had none to give.
    """
    in_result = exists().where(
        PanelMember.debate_id == seat.debate_id,
        PanelMember.judge_id == seat.judge_id,
    )
    gave_ballot = in_result.where(PanelMember.attendance == Attendance.GAVE_BALLOT)
    has_vote = seat.role.in_([role for role in JudgeRole if role.has_vote])
    return and_(
        ~_is_called_off(),
        or_(
            ~_has_result_with(Ballots.EACH_JUDGE),
            gave_ballot,
            and_(~has_vote, ~in_result),
        ),
    )


def _has_result_with(ballots: Ballots) -> ColumnElement[bool]:
    kinds = [kind for kind in ResultKind if kind.ballots == ballots]
    return Debate.result.has(DebateResult.kind.in_(kinds))


@final
class Toss(Base):
    """Which team has the side that speaks first, once a toss has decided it."""

    __tablename__ = TableName.TOSS
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "format", "round_kind"],
            [
                f"{TableName.DEBATE}.id",
                f"{TableName.DEBATE}.format",
                f"{TableName.DEBATE}.round_kind",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "first_team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
        CheckConstraint(
            column("format").in_(
                [
                    format_.name
                    for format_ in Format
                    if format_.rules.has_toss(RoundKind.ELIMINATION)
                ],
            ),
            name="ck_toss_format",
        ),
        CheckConstraint(
            f"round_kind = '{RoundKind.ELIMINATION.name}'",
            name="ck_toss_round_kind",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    round_kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind))
    format: Mapped[Format] = mapped_column(Enum(Format))
    first_team_id: Mapped[int]


@final
class DebateRoom(Base):
    """The room that a debate is in.

    This is not a column of the debate because SQLite checks uniqueness after each
    row that it updates, which stops two debates from swapping rooms. Deleting
    their rows here and adding new ones does not break the constraint.
    """

    __tablename__ = TableName.DEBATE_ROOM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "room_id"],
            [f"{TableName.ROOM}.tournament_id", f"{TableName.ROOM}.id"],
        ),
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [f"{TableName.DEBATE}.round_id", f"{TableName.DEBATE}.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("round_id", "room_id", name="uq_debate_room_round_room"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int]
    tournament_id: Mapped[int]
    room_id: Mapped[int] = mapped_column(index=True)

    room: Mapped[Room] = relationship(lazy="raise")


@final
class DebateTeam(Base):
    __tablename__ = TableName.DEBATE_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
        ),
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [f"{TableName.DEBATE}.round_id", f"{TableName.DEBATE}.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("debate_id", "team_id", name="uq_debate_team_team_id"),
        Index("ix_debate_team_round_id_debate_id", "round_id", "debate_id"),
    )

    team_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
    debate_id: Mapped[int]
    has_withdrawn: Mapped[bool] = column_property(
        is_withdrawn_from(team_id.column, round_id.column),
    )

    team: Mapped[Team] = relationship(lazy="raise")
    position: Mapped[DebatePosition] = relationship(lazy="raise")


@final
class DebatePosition(Base):
    """The position that the draw gives a team in its debate.

    This is not a column of the team's row for the same reason as `DebateRoom`. Two
    teams can swap positions without losing what else is recorded about them.
    """

    __tablename__ = TableName.DEBATE_POSITION
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "format", "round_kind"],
            [
                f"{TableName.DEBATE}.id",
                f"{TableName.DEBATE}.format",
                f"{TableName.DEBATE}.round_kind",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            or_(
                *(
                    and_(
                        column("format") == format_.name,
                        column("round_kind") == kind.name,
                        column("position_name").in_(
                            [
                                position.name
                                for position in format_.rules.positions_drawn(kind)
                            ],
                        ),
                    )
                    for format_ in Format
                    for kind in RoundKind
                ),
            ),
            name="ck_debate_position_name",
        ),
        UniqueConstraint("debate_id", "team_id", name="uq_debate_position_team"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    position_name: Mapped[str] = mapped_column(primary_key=True)
    team_id: Mapped[int]
    round_kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind))
    format: Mapped[Format] = mapped_column(Enum(Format))


@final
class DebateJudge(Base):
    __tablename__ = TableName.DEBATE_JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
        ),
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [f"{TableName.DEBATE}.round_id", f"{TableName.DEBATE}.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("round_id", "judge_id", name="uq_debate_judge_round_judge"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    round_id: Mapped[int]
    tournament_id: Mapped[int]
    role: Mapped[JudgeRole] = mapped_column(Enum(JudgeRole, create_constraint=True))


Index(
    "uq_debate_judge_chair",
    DebateJudge.debate_id,
    unique=True,
    sqlite_where=DebateJudge.role == JudgeRole.CHAIR,
)


@final
class AnnouncedDraw(Base):
    """A round whose draw people have been told about.

    There may have been nothing to tell them, if every debate was a forfeit.
    """

    __tablename__ = TableName.ANNOUNCED_DRAW

    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.ROUND}.id", ondelete="CASCADE"),
        primary_key=True,
    )


@final
class AnnouncedDebate(Base):
    """The room that people were told a debate is in, by the name that it had then."""

    __tablename__ = TableName.ANNOUNCED_DEBATE
    __table_args__ = (
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [f"{TableName.DEBATE}.round_id", f"{TableName.DEBATE}.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "round_id",
            "debate_id",
            name="uq_announced_debate_round_debate",
        ),
        UniqueConstraint(
            "round_id",
            "room_name",
            name="uq_announced_debate_round_room_name",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.ANNOUNCED_DRAW}.round_id", ondelete="CASCADE"),
    )
    room_name: Mapped[str]


@final
class AnnouncedTeam(Base):
    """The position that people were told a team has in a debate that was announced.

    Deleting the team, which is possible once it is out of the draw, leaves the
    position without one.
    """

    __tablename__ = TableName.ANNOUNCED_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
        ),
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [
                f"{TableName.ANNOUNCED_DEBATE}.round_id",
                f"{TableName.ANNOUNCED_DEBATE}.debate_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "format", "round_kind"],
            [
                f"{TableName.DEBATE}.id",
                f"{TableName.DEBATE}.format",
                f"{TableName.DEBATE}.round_kind",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            or_(
                *(
                    and_(
                        column("format") == format_.name,
                        column("round_kind") == kind.name,
                        column("position_name").in_(
                            [
                                position.name
                                for position in format_.rules.positions_announced(kind)
                            ],
                        ),
                    )
                    for format_ in Format
                    for kind in RoundKind
                ),
            ),
            name="ck_announced_team_position_name",
        ),
        UniqueConstraint(
            "round_id",
            "team_id",
            name="uq_announced_team_round_team",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    position_name: Mapped[str] = mapped_column(primary_key=True)
    team_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{TableName.TEAM}.id", ondelete="SET NULL"),
        index=True,
    )
    round_id: Mapped[int]
    tournament_id: Mapped[int]
    round_kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind))
    format: Mapped[Format] = mapped_column(Enum(Format))


@final
class AnnouncedJudge(Base):
    """The seat that people were told a judge has on a debate that was announced.

    Deleting the judge deletes it, because only a seat records who judged.
    """

    __tablename__ = TableName.ANNOUNCED_JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [
                f"{TableName.ANNOUNCED_DEBATE}.round_id",
                f"{TableName.ANNOUNCED_DEBATE}.debate_id",
            ],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "round_id",
            "judge_id",
            name="uq_announced_judge_round_judge",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    round_id: Mapped[int]
    tournament_id: Mapped[int]
    role: Mapped[JudgeRole] = mapped_column(Enum(JudgeRole, create_constraint=True))


Index(
    "uq_announced_judge_chair",
    AnnouncedJudge.debate_id,
    unique=True,
    sqlite_where=AnnouncedJudge.role == JudgeRole.CHAIR,
)


@final
class AcceptedSameInstitution(Base):
    """A conflict with a speaker from the judge's institution, accepted for a seat.

    The row stays while the two are not from the institution, or the tournament
    ignores institutions, so that the conflict is still accepted if it comes back.
    """

    __tablename__ = TableName.ACCEPTED_SAME_INSTITUTION
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "speaker_id"],
            [f"{TableName.SPEAKER}.tournament_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
            ondelete="CASCADE",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    team_id: Mapped[int]
    tournament_id: Mapped[int]
    institution_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )


@final
class AcceptedJudgeInstitutionConflict(Base):
    __tablename__ = TableName.ACCEPTED_JUDGE_INSTITUTION_CONFLICT
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["judge_id", "institution_id", "kind_id"],
            [
                f"{TableName.RECORDED_CONFLICT}.judge_id",
                f"{TableName.RECORDED_CONFLICT}.institution_id",
                f"{TableName.RECORDED_CONFLICT}.kind_id",
            ],
            ondelete="CASCADE",
        ),
        Index(
            "ix_accepted_judge_institution_conflict_judge_id_institution_id_kind_id",
            "judge_id",
            "institution_id",
            "kind_id",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    team_id: Mapped[int]
    institution_id: Mapped[int] = mapped_column(primary_key=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )


@final
class AcceptedJudgeSpeakerConflict(Base):
    __tablename__ = TableName.ACCEPTED_JUDGE_SPEAKER_CONFLICT
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["judge_id", "speaker_id", "kind_id"],
            [
                f"{TableName.RECORDED_CONFLICT}.judge_id",
                f"{TableName.RECORDED_CONFLICT}.speaker_id",
                f"{TableName.RECORDED_CONFLICT}.kind_id",
            ],
            ondelete="CASCADE",
        ),
        Index(
            "ix_accepted_judge_speaker_conflict_judge_id_speaker_id_kind_id",
            "judge_id",
            "speaker_id",
            "kind_id",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    team_id: Mapped[int]
    kind_id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )


@final
class AcceptedSpeakerInstitutionConflict(Base):
    __tablename__ = TableName.ACCEPTED_SPEAKER_INSTITUTION_CONFLICT
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["speaker_id", "institution_id", "kind_id"],
            [
                f"{TableName.RECORDED_CONFLICT}.speaker_id",
                f"{TableName.RECORDED_CONFLICT}.institution_id",
                f"{TableName.RECORDED_CONFLICT}.kind_id",
            ],
            ondelete="CASCADE",
        ),
        Index(
            (
                "ix_accepted_speaker_institution_conflict"
                "_speaker_id_institution_id_kind_id"
            ),
            "speaker_id",
            "institution_id",
            "kind_id",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int]
    institution_id: Mapped[int] = mapped_column(primary_key=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )


@final
class AcceptedJudgeJudgeConflict(Base):
    __tablename__ = TableName.ACCEPTED_JUDGE_JUDGE_CONFLICT
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "first_judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "second_judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["first_judge_id", "second_judge_id", "kind_id"],
            [
                f"{TableName.RECORDED_CONFLICT}.first_judge_id",
                f"{TableName.RECORDED_CONFLICT}.second_judge_id",
                f"{TableName.RECORDED_CONFLICT}.kind_id",
            ],
            ondelete="CASCADE",
        ),
        Index(
            "ix_accepted_judge_judge_conflict_first_judge_id_second_judge_id_kind_id",
            "first_judge_id",
            "second_judge_id",
            "kind_id",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    first_judge_id: Mapped[int] = mapped_column(primary_key=True)
    second_judge_id: Mapped[int] = mapped_column(primary_key=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )


@final
class AcceptedSharedInstitution(Base):
    """A conflict between judges who share an institution, accepted for a debate.

    The row stays while the judges do not share the institution, or the tournament
    ignores that they do, so that the conflict is still accepted if it comes back.
    """

    __tablename__ = TableName.ACCEPTED_SHARED_INSTITUTION
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "first_judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "second_judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "first_judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "first_judge_id < second_judge_id",
            name="ck_accepted_shared_institution_order",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    first_judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    second_judge_id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
    institution_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    level: Mapped[ConflictLevel] = mapped_column(
        Enum(ConflictLevel, create_constraint=True),
    )


class DebateResult(Base):
    """How a debate ended. Each kind of result has its own class and its own rows.

    Those rows point to the kind as well as to the debate, so a result cannot have
    rows of two kinds. Deleting it deletes them.
    """

    __tablename__ = TableName.DEBATE_RESULT
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "format", "round_kind"],
            [
                f"{TableName.DEBATE}.id",
                f"{TableName.DEBATE}.format",
                f"{TableName.DEBATE}.round_kind",
            ],
            ondelete="CASCADE",
        ),
        UniqueConstraint("debate_id", "kind", name="uq_debate_result_debate_id_kind"),
        CheckConstraint(
            or_(
                *(
                    and_(
                        column("format") == format_.name,
                        column("round_kind") == round_kind.name,
                        column("kind").in_(
                            [kind.name for kind in format_.results_taken(round_kind)],
                        ),
                    )
                    for format_ in Format
                    for round_kind in RoundKind
                ),
            ),
            name="ck_debate_result_kind",
        ),
    )
    __mapper_args__ = frozendict(polymorphic_on="kind", polymorphic_abstract=True)

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    round_kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind))
    format: Mapped[Format] = mapped_column(Enum(Format))
    kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))


@final
class Ruling(DebateResult):
    __tablename__ = TableName.RULING
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [f"{TableName.DEBATE_RESULT}.debate_id", f"{TableName.DEBATE_RESULT}.kind"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.RULING.name}'",
            name="ck_ruling_result_kind",
        ),
        CheckConstraint("trim(reason) != ''", name="ck_ruling_reason"),
    )
    __mapper_args__ = frozendict(polymorphic_identity=ResultKind.RULING)

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
    reason: Mapped[str]

    winners: Mapped[list[RulingWinner]] = relationship(lazy="raise")

    @classmethod
    def from_domain(cls, details: DebateDetails, ruling: rulings.Ruling) -> Self:
        return cls(
            debate_id=details.id,
            round_kind=details.round.kind,
            format=details.round.format,
            reason=ruling.reason,
            winners=[
                RulingWinner(team_id=team_id) for team_id in ruling.winning_team_ids
            ],
        )

    def to_domain(self) -> rulings.Ruling:
        return rulings.Ruling(
            winning_team_ids=frozenset(winner.team_id for winner in self.winners),
            reason=self.reason,
        )


@final
class RulingWinner(Base):
    """A team that a ruling has win its debate, or advance from it."""

    __tablename__ = TableName.RULING_WINNER
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
    )

    debate_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.RULING}.debate_id", ondelete="CASCADE"),
        primary_key=True,
    )
    team_id: Mapped[int] = mapped_column(primary_key=True)


class PanelDecision(DebateResult):
    """The result of a debate where each judge gives a ballot of their own."""

    __tablename__ = TableName.PANEL_DECISION
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "result_kind"],
            [f"{TableName.DEBATE_RESULT}.debate_id", f"{TableName.DEBATE_RESULT}.kind"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "debate_id",
            "result_kind",
            name="uq_panel_decision_debate_id_result_kind",
        ),
        CheckConstraint(
            column("result_kind").in_(
                [
                    kind.name
                    for kind in ResultKind
                    if kind.ballots == Ballots.EACH_JUDGE
                ],
            ),
            name="ck_panel_decision_result_kind",
        ),
    )
    __mapper_args__ = frozendict(polymorphic_abstract=True)

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))

    panel: Mapped[list[PanelMember]] = relationship(lazy="raise")

    def record_panel(
        self,
        tournament_id: int,
        gave: Collection[JudgeId],
        absent: Collection[JudgeId],
        casting_vote: JudgeId | NoCastingVote,
    ) -> Mapping[JudgeId, Ballot]:
        """Record who gave a ballot and who should have, and give the ballots."""
        ballots = {
            judge_id: Ballot(
                tournament_id=tournament_id,
                judge_id=judge_id,
                has_casting_vote=judge_id == casting_vote,
            )
            for judge_id in gave
        }
        self.panel = [
            *ballots.values(),
            *(
                AbsentJudge(tournament_id=tournament_id, judge_id=judge_id)
                for judge_id in absent
            ),
        ]
        return ballots

    def absent(self) -> frozenset[JudgeId]:
        return frozenset(
            JudgeId(member.judge_id)
            for member in self.panel
            if isinstance(member, AbsentJudge)
        )

    @property
    def casting_vote(self) -> JudgeId | NoCastingVote:
        for member in self.panel:
            if isinstance(member, Ballot) and member.has_casting_vote:
                return JudgeId(member.judge_id)
        return NoCastingVote

    def to_ballots[Side: OpposedSide, Marks: TeamMarks](
        self,
        marks: ByPosition[Side, Mapping[JudgeId, Marks]],
    ) -> PanelBallots[Side, Marks]:
        """Put the ballots together from what each judge gave each side."""
        judge_ids = sorted(
            JudgeId(member.judge_id)
            for member in self.panel
            if isinstance(member, Ballot)
        )
        return PanelBallots(
            by_judge=frozendict(
                {
                    judge_id: JudgeBallot(
                        ByPosition.in_order(
                            marks.kind,
                            [marks.of(side)[judge_id] for side in marks.kind],
                        ),
                    )
                    for judge_id in judge_ids
                },
            ),
        )


class PanelMember(Base):
    """A judge who should have given a ballot in a debate where each judge gives one.

    Its class says whether they did.
    """

    __tablename__ = TableName.PANEL_MEMBER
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
            ["tournament_id", "debate_id"],
            [f"{TableName.DEBATE}.tournament_id", f"{TableName.DEBATE}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
        ),
        UniqueConstraint(
            "debate_id",
            "judge_id",
            "attendance",
            name="uq_panel_member_debate_judge_attendance",
        ),
        CheckConstraint(
            f"attendance = '{Attendance.GAVE_BALLOT.name}' "
            f"OR result_kind = '{ResultKind.WSDC_PANEL_DECISION.name}'",
            name="ck_panel_member_absent_judge",
        ),
    )
    __mapper_args__ = frozendict(polymorphic_on="attendance", polymorphic_abstract=True)

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
    attendance: Mapped[Attendance] = mapped_column(
        Enum(Attendance, create_constraint=True),
    )


@final
class Ballot(PanelMember):
    """A judge's own ballot, which what they gave each speech points to.

    The judge has to stay on the debate for as long as it has the result.
    """

    __tablename__ = TableName.BALLOT
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "judge_id", "attendance"],
            [
                f"{TableName.PANEL_MEMBER}.debate_id",
                f"{TableName.PANEL_MEMBER}.judge_id",
                f"{TableName.PANEL_MEMBER}.attendance",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
        ),
        CheckConstraint(
            f"attendance = '{Attendance.GAVE_BALLOT.name}'",
            name="ck_ballot_attendance",
        ),
        Index(
            "uq_ballot_casting_vote",
            "debate_id",
            unique=True,
            sqlite_where=column("has_casting_vote"),
        ),
    )
    __mapper_args__ = frozendict(
        polymorphic_identity=Attendance.GAVE_BALLOT,
        polymorphic_load="inline",
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True)
    attendance: Mapped[Attendance] = mapped_column(Enum(Attendance))
    has_casting_vote: Mapped[bool]


@final
class AbsentJudge(PanelMember):
    """A judge who missed a WSDC debate, and so can leave it."""

    __mapper_args__ = frozendict(polymorphic_identity=Attendance.ABSENT)


@final
class SpeakerTag(Base):
    __tablename__ = TableName.SPEAKER_TAG
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "speaker_id"],
            [f"{TableName.SPEAKER}.tournament_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "tag_id"],
            [f"{TableName.TAG}.tournament_id", f"{TableName.TAG}.id"],
            ondelete="CASCADE",
        ),
    )

    speaker_id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]


@final
class BreakCategory(Base):
    """The break of a category with a lower sequence is made earlier."""

    __tablename__ = TableName.BREAK_CATEGORY
    __table_args__ = (
        UniqueConstraint(
            "tournament_id",
            "name",
            name="uq_break_category_tournament_name",
        ),
        UniqueConstraint(
            "tournament_id",
            "sequence",
            name="uq_break_category_tournament_sequence",
        ),
        UniqueConstraint(
            "tournament_id",
            "id",
            name="uq_break_category_tournament_id",
        ),
        CheckConstraint("size > 0", name="ck_break_category_size"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    sequence: Mapped[int]
    size: Mapped[int]
    multiple_breaks: Mapped[MultipleBreaks] = mapped_column(
        Enum(MultipleBreaks, create_constraint=True),
    )

    tournament: Mapped[Tournament] = relationship(lazy="raise", viewonly=True)
    tag_rule: Mapped[BreakCategoryTagRule | None] = relationship(
        lazy="raise",
        viewonly=True,
    )
    rounds: Mapped[list[Round]] = relationship(
        secondary=TableName.BREAK_ROUND,
        order_by="Round.sequence",
        lazy="raise",
        viewonly=True,
    )
    excluded_teams: Mapped[list[ExcludedTeam]] = relationship(
        lazy="raise",
        viewonly=True,
    )

    def to_schema(self) -> BreakCategorySchema:
        return BreakCategorySchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            sequence=self.sequence,
            bracket=Bracket.of(self.tournament.format.rules.bracket_kind, self.size),
            multiple_breaks=self.multiple_breaks,
            eligibility=(
                breaks.EveryTeam()
                if self.tag_rule is None
                else self.tag_rule.to_domain()
            ),
            round_ids=[round_.id for round_ in self.rounds],
            excluded_team_ids=frozenset(
                excluded.team_id for excluded in self.excluded_teams
            ),
        )


@final
class BreakCategoryTagRule(Base):
    """A category without a tag rule is one that every team is eligible for."""

    __tablename__ = TableName.BREAK_CATEGORY_TAG_RULE

    break_category_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.BREAK_CATEGORY}.id", ondelete="CASCADE"),
        primary_key=True,
    )
    speakers: Mapped[Speakers] = mapped_column(Enum(Speakers, create_constraint=True))

    tags: Mapped[list[BreakCategoryTag]] = relationship(
        order_by="BreakCategoryTag.tag_id",
        lazy="raise",
        viewonly=True,
    )

    def to_domain(self) -> breaks.TagRule:
        return breaks.TagRule(
            speakers=self.speakers,
            tag_ids=frozenset(tag.tag_id for tag in self.tags),
        )


@final
class BreakCategoryTag(Base):
    __tablename__ = TableName.BREAK_CATEGORY_TAG
    __table_args__ = (
        ForeignKeyConstraint(
            ["break_category_id"],
            [f"{TableName.BREAK_CATEGORY_TAG_RULE}.break_category_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "break_category_id"],
            [
                f"{TableName.BREAK_CATEGORY}.tournament_id",
                f"{TableName.BREAK_CATEGORY}.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "tag_id"],
            [f"{TableName.TAG}.tournament_id", f"{TableName.TAG}.id"],
        ),
    )

    break_category_id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]


@final
class ExcludedTeam(Base):
    __tablename__ = TableName.EXCLUDED_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "break_category_id"],
            [
                f"{TableName.BREAK_CATEGORY}.tournament_id",
                f"{TableName.BREAK_CATEGORY}.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
            ondelete="CASCADE",
        ),
    )

    break_category_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]


@final
class BreakingTeam(Base):
    """A team's seed in a break, where the best team is seed 1."""

    __tablename__ = TableName.BREAKING_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "break_category_id"],
            [
                f"{TableName.BREAK_CATEGORY}.tournament_id",
                f"{TableName.BREAK_CATEGORY}.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
        ),
        UniqueConstraint(
            "break_category_id",
            "team_id",
            name="uq_breaking_team_break_category_team",
        ),
        CheckConstraint("seed > 0", name="ck_breaking_team_seed"),
    )

    break_category_id: Mapped[int] = mapped_column(primary_key=True)
    seed: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(index=True)
    tournament_id: Mapped[int]


@final
class PassedOverTeam(Base):
    """A team that the break rule kept out, although one that came after it broke.

    The best of those in a break has place 1.
    """

    __tablename__ = TableName.PASSED_OVER_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "break_category_id"],
            [
                f"{TableName.BREAK_CATEGORY}.tournament_id",
                f"{TableName.BREAK_CATEGORY}.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
        ),
        UniqueConstraint(
            "break_category_id",
            "team_id",
            name="uq_passed_over_team_break_category_team",
        ),
        CheckConstraint("place > 0", name="ck_passed_over_team_place"),
    )

    break_category_id: Mapped[int] = mapped_column(primary_key=True)
    place: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(index=True)
    tournament_id: Mapped[int]


@final
class TiedTeam(Base):
    """A team's place in the order that the tab director chose for some level teams.

    The best tie of a break has number 1.
    """

    __tablename__ = TableName.TIED_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "break_category_id"],
            [
                f"{TableName.BREAK_CATEGORY}.tournament_id",
                f"{TableName.BREAK_CATEGORY}.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
        ),
        UniqueConstraint(
            "break_category_id",
            "team_id",
            name="uq_tied_team_break_category_team",
        ),
        CheckConstraint("tie_number > 0", name="ck_tied_team_tie_number"),
        CheckConstraint("place > 0", name="ck_tied_team_place"),
    )

    break_category_id: Mapped[int] = mapped_column(primary_key=True)
    tie_number: Mapped[int] = mapped_column(primary_key=True)
    place: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(index=True)
    tournament_id: Mapped[int]


@final
class BreakRound(Base):
    """One of the rounds of a category's break, which are held in order of sequence."""

    __tablename__ = TableName.BREAK_ROUND
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "break_category_id"],
            [
                f"{TableName.BREAK_CATEGORY}.tournament_id",
                f"{TableName.BREAK_CATEGORY}.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "round_id", "round_kind"],
            [
                f"{TableName.ROUND}.tournament_id",
                f"{TableName.ROUND}.id",
                f"{TableName.ROUND}.kind",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"round_kind = '{RoundKind.ELIMINATION.name}'",
            name="ck_break_round_round_kind",
        ),
    )

    break_category_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]
    round_kind: Mapped[RoundKind] = mapped_column(
        Enum(RoundKind, create_constraint=True),
    )


@final
class BreakDebate(Base):
    """Which of the debates of a category's round a debate is, counting from 1."""

    __tablename__ = TableName.BREAK_DEBATE
    __table_args__ = (
        ForeignKeyConstraint(
            ["round_id", "debate_id"],
            [f"{TableName.DEBATE}.round_id", f"{TableName.DEBATE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["break_category_id", "round_id"],
            [
                f"{TableName.BREAK_ROUND}.break_category_id",
                f"{TableName.BREAK_ROUND}.round_id",
            ],
        ),
        UniqueConstraint(
            "break_category_id",
            "round_id",
            "number",
            name="uq_break_debate_break_category_round_number",
        ),
        CheckConstraint("number > 0", name="ck_break_debate_number"),
        CheckConstraint("advancing_count > 0", name="ck_break_debate_advancing_count"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(index=True)
    break_category_id: Mapped[int]
    number: Mapped[int]
    advancing_count: Mapped[int]

    def to_schema(self) -> BreakDebateSchema:
        return BreakDebateSchema(
            debate_id=self.debate_id,
            break_category_id=self.break_category_id,
            round_id=self.round_id,
            number=self.number,
            advancing_count=self.advancing_count,
        )


@final
class BreakingJudge(Base):
    """Once a tournament has any, only these judges can judge its elimination rounds."""

    __tablename__ = TableName.BREAKING_JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
    )

    judge_id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(index=True)


@final
class JudgeScoreChange(Base):
    """The score that a judge has after a round, until a later round changes it."""

    __tablename__ = TableName.JUDGE_SCORE_CHANGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"score IN {tuple(JUDGE_SCORES)}",
            name="ck_judge_score_change_score",
        ),
    )

    judge_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]
    score: Mapped[int]

    def to_schema(self) -> ScoreChange:
        return ScoreChange(round_id=self.round_id, score=self.score)


class Feedback(Base):
    """Somebody's feedback on a judge of their debate. Its class says who gave it.

    Neither of them can leave the debate for as long as it has the feedback.
    """

    __tablename__ = TableName.FEEDBACK
    __table_args__ = (
        Column("team_id", Integer),
        Column("giver_id", Integer),
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
        ),
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
        ),
        ForeignKeyConstraint(
            ["debate_id", "giver_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
        ),
        UniqueConstraint(
            "debate_id",
            "team_id",
            "judge_id",
            name="uq_feedback_debate_team_judge",
        ),
        UniqueConstraint(
            "debate_id",
            "giver_id",
            "judge_id",
            name="uq_feedback_debate_giver_judge",
        ),
        CheckConstraint(
            or_(
                and_(
                    column("given_by") == FeedbackGiver.TEAM.name,
                    column("team_id").is_not(None),
                    column("giver_id").is_(None),
                ),
                and_(
                    column("given_by") == FeedbackGiver.JUDGE.name,
                    column("team_id").is_(None),
                    column("giver_id").is_not(None),
                ),
            ),
            name="ck_feedback_giver",
        ),
        CheckConstraint("giver_id <> judge_id", name="ck_feedback_other_judge"),
        CheckConstraint(
            f"score IN {tuple(JUDGE_SCORES)}",
            name="ck_feedback_score",
        ),
        {"sqlite_autoincrement": True},
    )
    __mapper_args__ = frozendict(polymorphic_on="given_by", polymorphic_abstract=True)

    id: Mapped[int] = mapped_column(primary_key=True)
    debate_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.DEBATE}.id", ondelete="CASCADE"),
    )
    given_by: Mapped[FeedbackGiver] = mapped_column(Enum(FeedbackGiver))
    judge_id: Mapped[int] = mapped_column(index=True)
    score: Mapped[int]
    comments: Mapped[str]

    seat: Mapped[DebateJudge] = relationship(
        foreign_keys=[debate_id, judge_id],
        lazy="raise",
        viewonly=True,
    )

    @abc.abstractmethod
    def giver(self) -> feedback.Giver: ...


@final
class FeedbackFromTeam(Feedback):
    __mapper_args__ = frozendict(polymorphic_identity=FeedbackGiver.TEAM)

    team_id: Mapped[int] = mapped_column(use_existing_column=True, nullable=True)

    @override
    def giver(self) -> feedback.FromTeam:
        return feedback.FromTeam(self.team_id)


@final
class FeedbackFromJudge(Feedback):
    __mapper_args__ = frozendict(polymorphic_identity=FeedbackGiver.JUDGE)

    giver_id: Mapped[int] = mapped_column(use_existing_column=True, nullable=True)

    @override
    def giver(self) -> feedback.FromJudge:
        return feedback.FromJudge(JudgeId(self.giver_id))
