# SQLAlchemy's ORM constructors return Any-parameterized types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""Database models.

This model contains the SQLAlchemy ORM models that represent the
database schema of Tabbit. Each model corresponds to a database table
and defines its columns, relationships, and behaviour.
"""

from typing import final

from sqlalchemy import ForeignKey
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import RoundStatus
from tabbit.database.enums import TableName


class Base(DeclarativeBase):
    """Base model for the application."""


@final
class Tournament(Base):
    __tablename__ = TableName.TOURNAMENT
    __table_args__ = (UniqueConstraint("slug", name="uq_tournament_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    slug: Mapped[str]

    judges: Mapped[list[Judge]] = relationship(
        back_populates="tournament",
        cascade="all, delete-orphan",
    )
    teams: Mapped[list[Team]] = relationship(
        back_populates="tournament",
        cascade="all, delete-orphan",
    )
    rounds: Mapped[list[Round]] = relationship(
        back_populates="tournament",
        cascade="all, delete-orphan",
    )
    tags: Mapped[list[Tag]] = relationship(
        back_populates="tournament",
        cascade="all, delete-orphan",
    )


@final
class Team(Base):
    __tablename__ = TableName.TEAM
    __table_args__ = (
        UniqueConstraint("tournament_id", "name", name="uq_team_tournament_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TOURNAMENT}.id"))
    name: Mapped[str]
    abbreviation: Mapped[str | None]

    tournament: Mapped[Tournament] = relationship(back_populates="teams")
    speakers: Mapped[list[Speaker]] = relationship(
        back_populates="team",
        cascade="all, delete-orphan",
    )


@final
class Speaker(Base):
    __tablename__ = TableName.SPEAKER

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    team_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TEAM}.id"))
    name: Mapped[str]

    team: Mapped[Team] = relationship(back_populates="speakers")
    tags: Mapped[list[Tag]] = relationship(
        secondary=TableName.SPEAKER_TAG,
        back_populates="speakers",
    )


@final
class Judge(Base):
    __tablename__ = TableName.JUDGE

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TOURNAMENT}.id"))
    name: Mapped[str]

    tournament: Mapped[Tournament] = relationship(back_populates="judges")
    tags: Mapped[list[Tag]] = relationship(
        secondary=TableName.JUDGE_TAG,
        back_populates="judges",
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
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TOURNAMENT}.id"))
    name: Mapped[str]
    abbreviation: Mapped[str | None]
    sequence: Mapped[int]
    status: Mapped[RoundStatus]

    tournament: Mapped[Tournament] = relationship(back_populates="rounds")
    motions: Mapped[list[Motion]] = relationship(
        back_populates="round",
        cascade="all, delete-orphan",
    )


@final
class Motion(Base):
    __tablename__ = TableName.MOTION

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    round_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.ROUND}.id"))
    text: Mapped[str]
    infoslide: Mapped[str | None]

    round: Mapped[Round] = relationship(back_populates="motions")


@final
class Tag(Base):
    __tablename__ = TableName.TAG
    __table_args__ = (
        UniqueConstraint("tournament_id", "name", name="uq_tag_tournament_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TOURNAMENT}.id"))
    name: Mapped[str]

    tournament: Mapped[Tournament] = relationship(back_populates="tags")
    speakers: Mapped[list[Speaker]] = relationship(
        secondary=TableName.SPEAKER_TAG,
        back_populates="tags",
    )
    judges: Mapped[list[Judge]] = relationship(
        secondary=TableName.JUDGE_TAG,
        back_populates="tags",
    )


@final
class SpeakerTag(Base):
    __tablename__ = TableName.SPEAKER_TAG
    __table_args__ = (UniqueConstraint("speaker_id", "tag_id", name="uq_speaker_tag"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    speaker_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.SPEAKER}.id"))
    tag_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TAG}.id"))


@final
class JudgeTag(Base):
    __tablename__ = TableName.JUDGE_TAG
    __table_args__ = (UniqueConstraint("judge_id", "tag_id", name="uq_judge_tag"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    judge_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.JUDGE}.id"))
    tag_id: Mapped[int] = mapped_column(ForeignKey(f"{TableName.TAG}.id"))
