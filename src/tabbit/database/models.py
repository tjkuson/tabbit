# SQLAlchemy's ORM constructors return Any-parameterised types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""A table repeats a column of a row that it points to where a constraint needs it."""

from typing import final

from sqlalchemy import Boolean
from sqlalchemy import CheckConstraint
from sqlalchemy import Enum
from sqlalchemy import ForeignKey
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy import Index
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import TableName
from tabbit.database.schemas.break_category import BreakCategory as BreakCategorySchema
from tabbit.database.schemas.breaks import BreakDebate as BreakDebateSchema
from tabbit.database.schemas.conflict import (
    JudgeInstitutionConflict as JudgeInstitutionConflictSchema,
)
from tabbit.database.schemas.conflict import (
    JudgeSpeakerConflict as JudgeSpeakerConflictSchema,
)
from tabbit.database.schemas.conflict import (
    SpeakerInstitutionConflict as SpeakerInstitutionConflictSchema,
)
from tabbit.database.schemas.conflict_kind import ConflictKind as ConflictKindSchema
from tabbit.database.schemas.debate import Debate as DebateSchema
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.debate import EliminationDebate as EliminationDebateSchema
from tabbit.database.schemas.debate import PreliminaryDebate as PreliminaryDebateSchema
from tabbit.database.schemas.feedback import (
    FeedbackFromJudge as FeedbackFromJudgeSchema,
)
from tabbit.database.schemas.feedback import FeedbackFromTeam as FeedbackFromTeamSchema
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
from tabbit.debating import british_parliamentary
from tabbit.debating import judges
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.breaks import Speakers
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import RoundKind


class Base(DeclarativeBase):
    pass


@final
class Tournament(Base):
    __tablename__ = TableName.TOURNAMENT
    __table_args__ = (
        UniqueConstraint("slug", name="uq_tournament_slug"),
        CheckConstraint(
            "slug <> '' AND slug NOT GLOB '*[^a-z0-9]*'",
            name="ck_tournament_slug",
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    slug: Mapped[str]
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
            same_institution_rule=self.same_institution_rule,
            panel_institution_rule=self.panel_institution_rule,
        )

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

    speakers: Mapped[list[Speaker]] = relationship(order_by="Speaker.id", lazy="raise")

    def to_schema(self) -> TeamSchema:
        return TeamSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            abbreviation=self.abbreviation,
        )

    def to_details(self) -> TeamDetails:
        return TeamDetails(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            abbreviation=self.abbreviation,
            speakers=[speaker.to_schema() for speaker in self.speakers],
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
    tags: Mapped[list[SpeakerTag]] = relationship(lazy="raise", viewonly=True)

    def to_schema(self) -> SpeakerSchema:
        return SpeakerSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            team_id=self.team_id,
            institution_id=self.institution_id,
            name=self.name,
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
        order_by=(
            "JudgeInstitutionConflict.institution_id, JudgeInstitutionConflict.kind_id"
        ),
        lazy="raise",
        viewonly=True,
    )
    speaker_conflicts: Mapped[list[JudgeSpeakerConflict]] = relationship(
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
                conflict.to_schema() for conflict in self.institution_conflicts
            ],
            speaker_conflicts=[
                conflict.to_schema() for conflict in self.speaker_conflicts
            ],
            judge_conflicts=[
                *(
                    conflict.to_schema(conflict.first_judge)
                    for conflict in self.judge_conflicts_as_second
                ),
                *(
                    conflict.to_schema(conflict.second_judge)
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


@final
class JudgeInstitutionConflict(Base):
    __tablename__ = TableName.JUDGE_INSTITUTION_CONFLICT
    __table_args__ = (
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
            ["tournament_id", "kind_id"],
            [
                f"{TableName.CONFLICT_KIND}.tournament_id",
                f"{TableName.CONFLICT_KIND}.id",
            ],
        ),
    )

    judge_id: Mapped[int] = mapped_column(primary_key=True)
    institution_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]

    institution: Mapped[Institution] = relationship(lazy="raise", viewonly=True)
    kind: Mapped[ConflictKind] = relationship(lazy="raise", viewonly=True)

    def to_schema(self) -> JudgeInstitutionConflictSchema:
        return JudgeInstitutionConflictSchema(
            institution=self.institution.to_schema(),
            kind=self.kind.to_schema(),
        )

    def to_domain(self) -> judges.JudgeInstitutionConflict:
        return judges.JudgeInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )


@final
class JudgeSpeakerConflict(Base):
    __tablename__ = TableName.JUDGE_SPEAKER_CONFLICT
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "speaker_id"],
            [f"{TableName.SPEAKER}.tournament_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "kind_id"],
            [
                f"{TableName.CONFLICT_KIND}.tournament_id",
                f"{TableName.CONFLICT_KIND}.id",
            ],
        ),
    )

    judge_id: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]

    speaker: Mapped[Speaker] = relationship(lazy="raise", viewonly=True)
    kind: Mapped[ConflictKind] = relationship(lazy="raise", viewonly=True)

    def to_schema(self) -> JudgeSpeakerConflictSchema:
        return JudgeSpeakerConflictSchema(
            speaker=self.speaker.to_schema(),
            team=self.speaker.team.to_schema(),
            kind=self.kind.to_schema(),
        )

    def to_domain(self) -> judges.JudgeSpeakerConflict:
        return judges.JudgeSpeakerConflict(kind_id=self.kind_id)


@final
class SpeakerInstitutionConflict(Base):
    __tablename__ = TableName.SPEAKER_INSTITUTION_CONFLICT
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "speaker_id"],
            [f"{TableName.SPEAKER}.tournament_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
        ),
        ForeignKeyConstraint(
            ["tournament_id", "kind_id"],
            [
                f"{TableName.CONFLICT_KIND}.tournament_id",
                f"{TableName.CONFLICT_KIND}.id",
            ],
        ),
    )

    speaker_id: Mapped[int] = mapped_column(primary_key=True)
    institution_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]

    institution: Mapped[Institution] = relationship(lazy="raise", viewonly=True)
    kind: Mapped[ConflictKind] = relationship(lazy="raise", viewonly=True)

    def to_schema(self) -> SpeakerInstitutionConflictSchema:
        return SpeakerInstitutionConflictSchema(
            institution=self.institution.to_schema(),
            kind=self.kind.to_schema(),
        )

    def to_domain(self) -> judges.SpeakerInstitutionConflict:
        return judges.SpeakerInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )


@final
class JudgeJudgeConflict(Base):
    __tablename__ = TableName.JUDGE_JUDGE_CONFLICT
    __table_args__ = (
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
        CheckConstraint(
            "first_judge_id < second_judge_id",
            name="ck_judge_judge_conflict_order",
        ),
    )

    first_judge_id: Mapped[int] = mapped_column(primary_key=True)
    second_judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    kind_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]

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
    kind: Mapped[ConflictKind] = relationship(lazy="raise", viewonly=True)

    def to_schema(self, other_judge: Judge) -> JudgeJudgeConflictSchema:
        return JudgeJudgeConflictSchema(
            judge=other_judge.to_schema(),
            kind=self.kind.to_schema(),
        )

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


@final
class Round(Base):
    __tablename__ = TableName.ROUND
    __table_args__ = (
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
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    sequence: Mapped[int]
    kind: Mapped[RoundKind] = mapped_column(Enum(RoundKind, create_constraint=True))
    adjudication: Mapped[Adjudication] = mapped_column(
        Enum(Adjudication, create_constraint=True),
    )

    def to_schema(self) -> RoundSchema:
        return RoundSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            sequence=self.sequence,
            name=self.name,
            abbreviation=self.abbreviation,
            kind=self.kind,
            adjudication=self.adjudication,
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
        UniqueConstraint("round_id", "id", name="uq_debate_round_id"),
        CheckConstraint("ballot_revision >= 0", name="ck_debate_ballot_revision"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.ROUND}.id", ondelete="CASCADE"),
    )

    ballot_revision: Mapped[int]

    round: Mapped[Round] = relationship(lazy="raise")
    debate_room: Mapped[DebateRoom] = relationship(lazy="raise")
    teams: Mapped[list[DebateTeam]] = relationship(lazy="raise")
    break_debate: Mapped[BreakDebate | None] = relationship(lazy="raise")

    def to_schema(self) -> DebateSchema:
        team_ids = {team.position: team.team_id for team in self.teams}
        if self.break_debate is None:
            return PreliminaryDebateSchema(
                id=self.id,
                round_id=self.round_id,
                room_id=self.debate_room.room_id,
                team_ids=team_ids,
            )

        return EliminationDebateSchema(
            id=self.id,
            round_id=self.round_id,
            room_id=self.debate_room.room_id,
            team_ids=team_ids,
            break_category_id=self.break_debate.break_category_id,
            number=self.break_debate.number,
            advancing_count=self.break_debate.advancing_count,
        )

    def to_details(self) -> DebateDetails:
        teams = {team.position: team.team.to_details() for team in self.teams}
        return DebateDetails(
            id=self.id,
            round=self.round.to_schema(),
            room=self.debate_room.room.to_schema(),
            teams={position: teams[position] for position in DebatePosition},
            debate=self.to_domain(),
            ballot_revision=self.ballot_revision,
        )

    @classmethod
    def from_domain(
        cls,
        round_model: Round,
        debate: british_parliamentary.UndecidedPreliminaryDebate,
        room_id: int,
    ) -> Debate:
        return cls(
            round_id=round_model.id,
            ballot_revision=0,
            debate_room=DebateRoom(
                tournament_id=round_model.tournament_id,
                room_id=room_id,
            ),
            teams=[
                DebateTeam(
                    tournament_id=round_model.tournament_id,
                    team_id=team_id,
                    position=position,
                    pulled_up=team_id in debate.pulled_up,
                )
                for position, team_id in debate.seating.team_ids.items()
            ],
            break_debate=None,
        )

    @classmethod
    def from_break(
        cls,
        round_model: Round,
        break_category_id: int,
        number: int,
        debate: british_parliamentary.UndecidedEliminationDebate,
        room_id: int,
    ) -> Debate:
        return cls(
            round_id=round_model.id,
            ballot_revision=0,
            debate_room=DebateRoom(
                tournament_id=round_model.tournament_id,
                room_id=room_id,
            ),
            teams=[
                DebateTeam(
                    tournament_id=round_model.tournament_id,
                    team_id=team_id,
                    position=position,
                    pulled_up=False,
                )
                for position, team_id in debate.seating.team_ids.items()
            ],
            break_debate=BreakDebate(
                break_category_id=break_category_id,
                number=number,
                advancing_count=debate.advancing_count,
            ),
        )

    def to_domain(self) -> british_parliamentary.Debate:
        if self.break_debate is None:
            return self.to_preliminary()

        return self.break_debate.to_domain(self._seating(), self.ballot_revision)

    def to_preliminary(self) -> british_parliamentary.PreliminaryDebate:
        seating = self._seating()
        pulled_up = frozenset(team.team_id for team in self.teams if team.pulled_up)
        if self.ballot_revision == 0:
            return british_parliamentary.UndecidedPreliminaryDebate(
                seating=seating,
                pulled_up=pulled_up,
            )

        speeches = {}
        for team in self.teams:
            first, second = team.speeches
            speeches[team.position] = (first.to_domain(), second.to_domain())
        return british_parliamentary.DecidedPreliminaryDebate(
            seating=seating,
            pulled_up=pulled_up,
            ballot=british_parliamentary.PreliminaryBallot(
                speeches=frozendict(speeches)
            ),
        )

    def _seating(self) -> british_parliamentary.Seating:
        team_ids = {team.position: team.team_id for team in self.teams}
        return british_parliamentary.Seating(frozendict(team_ids))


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
        UniqueConstraint("debate_id", "position", name="uq_debate_team_position"),
        UniqueConstraint("debate_id", "team_id", name="uq_debate_team_team_id"),
        Index("ix_debate_team_round_id_debate_id", "round_id", "debate_id"),
    )

    team_id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
    debate_id: Mapped[int]
    position: Mapped[DebatePosition] = mapped_column(
        Enum(DebatePosition, create_constraint=True),
    )
    pulled_up: Mapped[bool] = mapped_column(Boolean(create_constraint=True))

    team: Mapped[Team] = relationship(lazy="raise")
    speeches: Mapped[list[Speech]] = relationship(
        order_by="Speech.sequence",
        lazy="raise",
    )


@final
class DebateJudge(Base):
    """A judge's seat on the panel of a debate."""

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
    round_id: Mapped[int]
    room_name: Mapped[str]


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
                f"{TableName.JUDGE_INSTITUTION_CONFLICT}.judge_id",
                f"{TableName.JUDGE_INSTITUTION_CONFLICT}.institution_id",
                f"{TableName.JUDGE_INSTITUTION_CONFLICT}.kind_id",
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
                f"{TableName.JUDGE_SPEAKER_CONFLICT}.judge_id",
                f"{TableName.JUDGE_SPEAKER_CONFLICT}.speaker_id",
                f"{TableName.JUDGE_SPEAKER_CONFLICT}.kind_id",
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
                f"{TableName.SPEAKER_INSTITUTION_CONFLICT}.speaker_id",
                f"{TableName.SPEAKER_INSTITUTION_CONFLICT}.institution_id",
                f"{TableName.SPEAKER_INSTITUTION_CONFLICT}.kind_id",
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
                f"{TableName.JUDGE_JUDGE_CONFLICT}.first_judge_id",
                f"{TableName.JUDGE_JUDGE_CONFLICT}.second_judge_id",
                f"{TableName.JUDGE_JUDGE_CONFLICT}.kind_id",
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


@final
class Speech(Base):
    __tablename__ = TableName.SPEECH
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
        ),
        Index("ix_speech_team_id_speaker_id", "team_id", "speaker_id"),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    speaker_id: Mapped[int]
    points: Mapped[int]

    def to_domain(self) -> british_parliamentary.Speech:
        return british_parliamentary.Speech(
            speaker_id=self.speaker_id,
            points=self.points,
        )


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
class JudgeTag(Base):
    __tablename__ = TableName.JUDGE_TAG
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "judge_id"],
            [f"{TableName.JUDGE}.tournament_id", f"{TableName.JUDGE}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "tag_id"],
            [f"{TableName.TAG}.tournament_id", f"{TableName.TAG}.id"],
            ondelete="CASCADE",
        ),
    )

    judge_id: Mapped[int] = mapped_column(primary_key=True)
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

    tag_rule: Mapped[BreakCategoryTagRule | None] = relationship(
        lazy="raise",
        viewonly=True,
    )

    def to_schema(self) -> BreakCategorySchema:
        return BreakCategorySchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
            sequence=self.sequence,
            size=british_parliamentary.break_size(self.size),
            multiple_breaks=self.multiple_breaks,
            eligibility=(
                breaks.EveryTeam()
                if self.tag_rule is None
                else self.tag_rule.to_domain()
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
    """A tag that a category's rule counts."""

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

    team: Mapped[Team] = relationship(lazy="raise", viewonly=True)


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

    advancing_teams: Mapped[list[AdvancingTeam]] = relationship(
        lazy="raise",
        viewonly=True,
    )

    def to_schema(self) -> BreakDebateSchema:
        return BreakDebateSchema(
            debate_id=self.debate_id,
            break_category_id=self.break_category_id,
            round_id=self.round_id,
            number=self.number,
            advancing_count=self.advancing_count,
        )

    def to_domain(
        self,
        seating: british_parliamentary.Seating,
        ballot_revision: int,
    ) -> british_parliamentary.EliminationDebate:
        if ballot_revision == 0:
            return british_parliamentary.UndecidedEliminationDebate(
                seating=seating,
                advancing_count=self.advancing_count,
            )

        advancing_ids = {
            advancing_team.team_id for advancing_team in self.advancing_teams
        }
        advancing = frozenset(
            position
            for position, team_id in seating.team_ids.items()
            if team_id in advancing_ids
        )
        return british_parliamentary.DecidedEliminationDebate(
            seating=seating,
            advancing_count=self.advancing_count,
            ballot=british_parliamentary.EliminationBallot(advancing),
        )


@final
class AdvancingTeam(Base):
    """A team that advances from an elimination debate, or wins it if it is a final."""

    __tablename__ = TableName.ADVANCING_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
    )

    debate_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.BREAK_DEBATE}.debate_id", ondelete="CASCADE"),
        primary_key=True,
    )
    team_id: Mapped[int] = mapped_column(primary_key=True)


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


@final
class FeedbackFromTeam(Base):
    """A team's feedback on a judge who delivered the adjudication in its debate."""

    __tablename__ = TableName.FEEDBACK_FROM_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "team_id"],
            [f"{TableName.DEBATE_TEAM}.debate_id", f"{TableName.DEBATE_TEAM}.team_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"score IN {tuple(JUDGE_SCORES)}",
            name="ck_feedback_from_team_score",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    score: Mapped[int]
    comments: Mapped[str]

    seat: Mapped[DebateJudge] = relationship(lazy="raise", viewonly=True)

    def to_schema(self, *, is_taken: bool) -> FeedbackFromTeamSchema:
        return FeedbackFromTeamSchema(
            debate_id=self.debate_id,
            round_id=self.seat.round_id,
            team_id=self.team_id,
            judge_id=self.judge_id,
            judge_role=self.seat.role,
            is_taken=is_taken,
            score=self.score,
            comments=self.comments,
        )


@final
class FeedbackFromJudge(Base):
    """A judge's feedback on another judge of their debate."""

    __tablename__ = TableName.FEEDBACK_FROM_JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["debate_id", "giver_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["debate_id", "judge_id"],
            [
                f"{TableName.DEBATE_JUDGE}.debate_id",
                f"{TableName.DEBATE_JUDGE}.judge_id",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "giver_id <> judge_id",
            name="ck_feedback_from_judge_other_judge",
        ),
        CheckConstraint(
            f"score IN {tuple(JUDGE_SCORES)}",
            name="ck_feedback_from_judge_score",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    giver_id: Mapped[int] = mapped_column(primary_key=True)
    judge_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    score: Mapped[int]
    comments: Mapped[str]

    seat: Mapped[DebateJudge] = relationship(
        foreign_keys=[debate_id, judge_id],
        lazy="raise",
        viewonly=True,
    )
    giver_seat: Mapped[DebateJudge] = relationship(
        foreign_keys=[debate_id, giver_id],
        lazy="raise",
        viewonly=True,
    )

    def to_schema(self, *, is_taken: bool) -> FeedbackFromJudgeSchema:
        return FeedbackFromJudgeSchema(
            debate_id=self.debate_id,
            round_id=self.seat.round_id,
            giver_id=self.giver_id,
            giver_role=self.giver_seat.role,
            judge_id=self.judge_id,
            judge_role=self.seat.role,
            is_taken=is_taken,
            score=self.score,
            comments=self.comments,
        )
