# SQLAlchemy's ORM constructors return Any-parameterised types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""The results of British Parliamentary debates."""

from typing import final
from typing import override

from sqlalchemy import CheckConstraint
from sqlalchemy import Enum
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy import Index
from sqlalchemy import column
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from tabbit.database.enums import TableName
from tabbit.database.models._base import Base
from tabbit.database.models._shared import DebateResult
from tabbit.database.models._shared import Tournament
from tabbit.debating import british_parliamentary
from tabbit.debating.formats import Format
from tabbit.debating.results import ResultKind


@final
class BritishParliamentaryTournament(Tournament):
    __mapper_args__ = frozendict(polymorphic_identity=Format.BRITISH_PARLIAMENTARY)

    @override
    def regulations(self) -> british_parliamentary.Regulations:
        return british_parliamentary.Regulations()


@final
class BritishParliamentaryPreliminaryResult(DebateResult):
    __mapper_args__ = frozendict(
        polymorphic_identity=ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY,
    )

    speeches: Mapped[list[BritishParliamentarySpeech]] = relationship(
        order_by="BritishParliamentarySpeech.sequence",
        lazy="raise",
    )


@final
class BritishParliamentaryEliminationResult(DebateResult):
    __mapper_args__ = frozendict(
        polymorphic_identity=ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION,
    )

    advancing_teams: Mapped[list[BritishParliamentaryAdvancingTeam]] = relationship(
        lazy="raise",
    )


@final
class BritishParliamentarySpeech(Base):
    __tablename__ = TableName.BRITISH_PARLIAMENTARY_SPEECH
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
        ForeignKeyConstraint(
            ["team_id", "speaker_id"],
            [f"{TableName.SPEAKER}.team_id", f"{TableName.SPEAKER}.id"],
        ),
        CheckConstraint(
            f"result_kind = '{ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY.name}'",
            name="ck_british_parliamentary_speech_result_kind",
        ),
        CheckConstraint(
            "sequence BETWEEN 1 AND 2", name="ck_british_parliamentary_speech_sequence"
        ),
        CheckConstraint(
            column("points").between(
                british_parliamentary.Speech.allowed_points[0],
                british_parliamentary.Speech.allowed_points[-1],
            ),
            name="ck_british_parliamentary_speech_points",
        ),
        Index(
            "ix_british_parliamentary_speech_team_id_speaker_id",
            "team_id",
            "speaker_id",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
    speaker_id: Mapped[int]
    points: Mapped[int]

    def to_domain(self) -> british_parliamentary.Speech:
        return british_parliamentary.Speech(
            speaker_id=self.speaker_id,
            points=self.points,
        )


@final
class BritishParliamentaryAdvancingTeam(Base):
    """A team that advances from a British Parliamentary debate, or wins the final."""

    __tablename__ = TableName.BRITISH_PARLIAMENTARY_ADVANCING_TEAM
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
            f"result_kind = '{ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION.name}'",
            name="ck_british_parliamentary_advancing_team_result_kind",
        ),
    )

    debate_id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(primary_key=True)
    result_kind: Mapped[ResultKind] = mapped_column(Enum(ResultKind))
