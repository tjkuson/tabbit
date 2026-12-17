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
from tabbit.database.schemas.debate import Debate as DebateSchema
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge as JudgeSchema
from tabbit.database.schemas.motion import Motion as MotionSchema
from tabbit.database.schemas.room import Room as RoomSchema
from tabbit.database.schemas.round import Round as RoundSchema
from tabbit.database.schemas.speaker import Speaker as SpeakerSchema
from tabbit.database.schemas.tag import Tag as TagSchema
from tabbit.database.schemas.team import Team as TeamSchema
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament as TournamentSchema
from tabbit.debating import british_parliamentary
from tabbit.debating.british_parliamentary import DebatePosition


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

    def to_schema(self) -> TournamentSchema:
        return TournamentSchema(
            id=self.id,
            name=self.name,
            abbreviation=self.abbreviation,
            slug=self.slug,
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
    __tablename__ = TableName.SPEAKER
    __table_args__ = (
        UniqueConstraint("team_id", "id", name="uq_speaker_team_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TEAM}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]

    def to_schema(self) -> SpeakerSchema:
        return SpeakerSchema(
            id=self.id,
            team_id=self.team_id,
            name=self.name,
        )


@final
class Judge(Base):
    __tablename__ = TableName.JUDGE
    __table_args__ = (
        UniqueConstraint("tournament_id", "id", name="uq_judge_tournament_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.TOURNAMENT}.id", ondelete="CASCADE"),
    )
    name: Mapped[str]

    def to_schema(self) -> JudgeSchema:
        return JudgeSchema(
            id=self.id,
            tournament_id=self.tournament_id,
            name=self.name,
        )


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
class Motion(Base):
    __tablename__ = TableName.MOTION
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{TableName.ROUND}.id", ondelete="CASCADE"),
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
    announced_room_name: Mapped[str]

    round: Mapped[Round] = relationship(lazy="raise")
    debate_room: Mapped[DebateRoom] = relationship(lazy="raise")
    teams: Mapped[list[DebateTeam]] = relationship(lazy="raise")

    def to_schema(self) -> DebateSchema:
        return DebateSchema(
            id=self.id,
            round_id=self.round_id,
            room_id=self.debate_room.room_id,
            announced_room_name=self.announced_room_name,
            team_ids={team.position: team.team_id for team in self.teams},
        )

    def to_details(self) -> DebateDetails:
        teams = {team.position: team.team.to_details() for team in self.teams}
        return DebateDetails(
            id=self.id,
            round=self.round.to_schema(),
            room=self.debate_room.room.to_schema(),
            announced_room_name=self.announced_room_name,
            teams={position: teams[position] for position in DebatePosition},
            debate=self.to_domain(),
            ballot_revision=self.ballot_revision,
        )

    @classmethod
    def from_domain(
        cls,
        round_model: Round,
        debate: british_parliamentary.UndecidedDebate,
        room: RoomSchema,
    ) -> Debate:
        return cls(
            round_id=round_model.id,
            ballot_revision=0,
            announced_room_name=room.name,
            debate_room=DebateRoom(
                tournament_id=round_model.tournament_id,
                room_id=room.id,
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

    The team can also be found through the speaker, and the tournament through
    the tag. They are stored here too so that the database can ensure that the
    speaker and tag are in the same tournament.
    """

    __tablename__ = TableName.SPEAKER_TAG
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "team_id"],
            [f"{TableName.TEAM}.tournament_id", f"{TableName.TEAM}.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "tag_id"],
            [f"{TableName.TAG}.tournament_id", f"{TableName.TAG}.id"],
            ondelete="CASCADE",
        ),
    )

    speaker_id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int]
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
    tag_id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int]
