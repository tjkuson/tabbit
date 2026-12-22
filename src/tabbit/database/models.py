# SQLAlchemy's ORM constructors return Any-parameterized types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""Database models.

This module contains the SQLAlchemy ORM models that represent the
database schema of Tabbit. Each model corresponds to a database table
and defines its columns, relationships, and behaviour.
"""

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
from tabbit.database.schemas.institution import Institution as InstitutionSchema
from tabbit.database.schemas.judge import Judge as JudgeSchema
from tabbit.database.schemas.judge import JudgeDetails
from tabbit.database.schemas.judge import JudgeJudgeConflict as JudgeJudgeConflictSchema
from tabbit.database.schemas.motion import Motion as MotionSchema
from tabbit.database.schemas.room import Room as RoomSchema
from tabbit.database.schemas.round import Round as RoundSchema
from tabbit.database.schemas.speaker import Speaker as SpeakerSchema
from tabbit.database.schemas.tag import Tag as TagSchema
from tabbit.database.schemas.team import Team as TeamSchema
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament as TournamentSchema
from tabbit.debating import british_parliamentary
from tabbit.debating import judges
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.judges import ALLOWED_BASE_SCORES
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule


class Base(DeclarativeBase):
    """Base model for the application."""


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

    def to_schema(self) -> TournamentSchema:
        return TournamentSchema(
            id=self.id,
            name=self.name,
            abbreviation=self.abbreviation,
            slug=self.slug,
            same_institution_rule=self.same_institution_rule,
            panel_institution_rule=self.panel_institution_rule,
        )


@final
class Institution(Base):
    """Where speakers and judges are from, such as a university's debating union.

    Two names with the same name key count as one name. This stops a tournament from
    having two institutions for one union, which would hide the conflicts between its
    members.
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
    """A member of a team, who can be from a different institution to the others.

    The tournament can also be found through the team. It is stored here too so
    that the database can ensure that the team and institution are in the same
    tournament.
    """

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
    """A judge, who should not be given a role above their highest one."""

    __tablename__ = TableName.JUDGE
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "institution_id"],
            [f"{TableName.INSTITUTION}.tournament_id", f"{TableName.INSTITUTION}.id"],
        ),
        UniqueConstraint("tournament_id", "id", name="uq_judge_tournament_id"),
        CheckConstraint(
            f"base_score IN {tuple(ALLOWED_BASE_SCORES)}",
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
    """A reason for a conflict, such as having been a speaker's teammate."""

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
    """A judge's conflict with an institution, such as one that they coach.

    It is a conflict with every speaker who is from the institution, or who has a
    conflict with it too. The tournament's rule decides what happens with the
    institution that the judge is from.

    The tournament can also be found through the judge, the institution, or the
    kind. It is stored here too so that the database can ensure that they are in the
    same tournament.
    """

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
    """A judge's conflict with one speaker.

    The tournament can also be found through the judge, the speaker, or the kind. It
    is stored here too so that the database can ensure that they are in the same
    tournament.
    """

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
    """A speaker's conflict with an institution, such as one that they have left.

    It is a conflict with every judge who is from the institution, or who has a
    conflict with it too. The tournament's rule decides what happens with the
    institution that the speaker is from.

    The tournament can also be found through the speaker, the institution, or the
    kind. It is stored here too so that the database can ensure that they are in the
    same tournament.
    """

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
    """A conflict between two judges, who should not be on a debate together.

    Each pair is stored once for each kind, with the judge who has the lower ID
    first.

    The tournament can also be found through either judge or the kind. It is stored
    here too so that the database can ensure that they are in the same tournament.
    """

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
    """A room that debates can be held in.

    A room with a lower sequence is used before one with a higher sequence.
    """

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
            "sequence",
            name="uq_round_tournament_sequence",
        ),
        UniqueConstraint("tournament_id", "id", name="uq_round_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    sequence: Mapped[int]

    def to_schema(self) -> RoundSchema:
        return RoundSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            sequence=self.sequence,
            name=self.name,
            abbreviation=self.abbreviation,
        )


@final
class UnavailableTeam(Base):
    """A team that misses a round.

    A team can debate in every round that is not listed here.

    The tournament can also be found through the team or the round. It is stored
    here too so that the database can ensure that they are in the same tournament.
    """

    __tablename__ = TableName.UNAVAILABLE_TEAM
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_id"],
            [f"{TableName.ROUND}.tournament_id", f"{TableName.ROUND}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
            ondelete="CASCADE",
        ),
    )

    round_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tournament_id: Mapped[int]


@final
class UnavailableRoom(Base):
    """A room that a round cannot use.

    A round can use every room that is not listed here.

    The tournament can also be found through the room or the round. It is stored
    here too so that the database can ensure that they are in the same tournament.
    """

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
    """A judge who cannot judge in a round.

    A judge can judge in every round that is not listed here.

    The tournament can also be found through the judge or the round. It is stored
    here too so that the database can ensure that they are in the same tournament.
    """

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

    def to_schema(self) -> DebateSchema:
        return DebateSchema(
            id=self.id,
            round_id=self.round_id,
            room_id=self.debate_room.room_id,
            team_ids={team.position: team.team_id for team in self.teams},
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
        debate: british_parliamentary.UndecidedDebate,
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
                for position, team_id in debate.team_ids.items()
            ],
        )

    def to_domain(self) -> british_parliamentary.Debate:
        team_ids = frozendict({team.position: team.team_id for team in self.teams})
        pulled_up = frozenset(team.team_id for team in self.teams if team.pulled_up)
        if self.ballot_revision == 0:
            return british_parliamentary.UndecidedDebate(
                team_ids=team_ids,
                pulled_up=pulled_up,
            )

        speeches = {}
        for team in self.teams:
            first, second = team.speeches
            speeches[team.position] = (first.to_domain(), second.to_domain())
        return british_parliamentary.DecidedDebate(
            team_ids=team_ids,
            pulled_up=pulled_up,
            ballot=british_parliamentary.Ballot(speeches=frozendict(speeches)),
        )


@final
class DebateRoom(Base):
    """The room that a debate is in.

    The round and tournament can also be found through the debate. They are
    stored here too so that the database can ensure that the room and debate are
    in the same tournament, and that the room has only one debate per round.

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
    """A team's position in a debate.

    The round and tournament can also be found through the debate. They are
    stored here too so that the database can ensure that the team and debate
    are in the same tournament, and that the team is in only one debate per
    round.
    """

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
    """A judge's seat on the panel of a debate, which has at most one chair.

    The round and tournament can also be found through the debate. They are
    stored here too so that the database can ensure that the judge and debate
    are in the same tournament, and that the judge is on only one debate per
    round.

    A judge who has a seat cannot be deleted.
    """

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
    """The room that people were told a debate is in, by the name that it had then.

    A debate has one once the draw of its round has been announced. The round can
    also be found through the debate. It is stored here too so that the database
    can ensure that only one debate per round is announced in a room.
    """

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

    It has the same rules as a seat: a debate has at most one chair, and a judge is
    on only one debate per round, in their own tournament. Deleting the judge
    deletes it, because only a seat records who judged.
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

    The team and tournament are stored so that the database can ensure that the
    speaker is in the debate, and that the institution is in their tournament.

    The level is the one that the conflict had when it was last accepted, and it
    has to be accepted again if it gets worse than that. The row stays while the
    two are not from the institution, or the tournament ignores institutions, so
    that the conflict is still accepted if it comes back.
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
    """A recorded conflict with a speaker's institution that was accepted for a seat.

    The team is stored so that the database can ensure that the speaker is in the
    debate.

    It goes when the recorded conflict does. The level is the one that the conflict
    had when it was last accepted, and it has to be accepted again if it gets worse
    than that.
    """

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
    """A recorded conflict with a speaker that was accepted for a seat.

    The team is stored so that the database can ensure that the speaker is in the
    debate.

    It goes when the recorded conflict does. The level is the one that the conflict
    had when it was last accepted, and it has to be accepted again if it gets worse
    than that.
    """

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
    """A speaker's recorded conflict with an institution that was accepted for a seat.

    The team is stored so that the database can ensure that the speaker is in the
    debate.

    It goes when the recorded conflict does. The level is the one that the conflict
    had when it was last accepted, and it has to be accepted again if it gets worse
    than that.
    """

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
    """A recorded conflict between two judges that was accepted for a debate.

    It goes when the recorded conflict does, or when either judge leaves the debate.
    The level is the one that the conflict had when it was last accepted, and it has
    to be accepted again if it gets worse than that.
    """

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

    The tournament is stored so that the database can ensure that the institution
    is in the judges' tournament.

    It goes when either judge leaves the debate. The level is the one that the
    conflict had when it was last accepted, and it has to be accepted again if it
    gets worse than that. The row stays while the judges do not share the
    institution, or the tournament ignores that they do, so that the conflict is
    still accepted if it comes back.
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
    """A tag that a speaker has.

    The tournament can also be found through the speaker or the tag. It is stored
    here too so that the database can ensure that the speaker and tag are in the
    same tournament.
    """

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
    """A tag that a judge has.

    The tournament can also be found through the judge or the tag. It is stored
    here too so that the database can ensure that the judge and tag are in the
    same tournament.
    """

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
