# SQLAlchemy's ORM constructors return Any-parameterised types, which
# are assignable to Mapped[T] but not subtypes of it.
# ty: ignore[unsound-assignment]

"""What only British Parliamentary tournaments have."""

from collections.abc import Mapping
from collections.abc import Sequence
from typing import Self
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
from tabbit.database.models._shared import BreakDebate
from tabbit.database.models._shared import Debate
from tabbit.database.models._shared import DebateResult
from tabbit.database.models._shared import Round
from tabbit.database.models._shared import Ruling
from tabbit.database.models._shared import Tournament
from tabbit.database.models._shared import list_rounds
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.formats import Format
from tabbit.debating.formats import Regulations
from tabbit.debating.formats import ResultKind
from tabbit.debating.formats import TabbitResultKindError
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats.british_parliamentary import Position
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.regulations import Stage
from tabbit.debating.regulations import TabbitOtherFormatError
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.teams import Entrant


@final
class BritishParliamentaryTournament(Tournament):
    __mapper_args__ = frozendict(polymorphic_identity=Format.BRITISH_PARLIAMENTARY)

    @override
    def regulations(self) -> british_parliamentary.Regulations:
        return british_parliamentary.Regulations()

    @override
    def change_regulations(self, regulations: Regulations, _stage: Stage, /) -> None:
        if not isinstance(regulations, british_parliamentary.Regulations):
            raise TabbitOtherFormatError

    @override
    def to_preliminary(
        self,
        debate: Debate,
        schedule: DrawSchedule,
    ) -> british_parliamentary.PreliminaryDebate:
        positions = debate.positions_drawn(Position)
        match debate.result:
            case BritishParliamentaryPreliminaryResult():
                outcome = debate.result.to_domain(positions)
            case Ruling():
                outcome = debate.result.to_domain()
            case None:
                outcome = Undecided
            case _:  # pragma: no cover
                raise TabbitResultKindError
        return british_parliamentary.PreliminaryDebate(
            positions=positions,
            outcome=outcome,
        )

    @override
    def to_elimination(
        self,
        debate: Debate,
        break_debate: BreakDebate,
    ) -> british_parliamentary.EliminationDebate:
        positions = debate.positions_drawn(Position)
        match debate.result:
            case BritishParliamentaryEliminationResult():
                outcome = debate.result.to_domain(positions)
            case Ruling():
                outcome = debate.result.to_domain()
            case None:
                outcome = Undecided
            case _:  # pragma: no cover
                raise TabbitResultKindError
        return british_parliamentary.EliminationDebate(
            positions=positions,
            advancing_count=break_debate.advancing_count,
            outcome=outcome,
        )

    @override
    def to_tab(
        self,
        entrants: Mapping[int, Entrant],
        rounds: Mapping[Round, Sequence[Debate]],
        schedule: DrawSchedule,
    ) -> british_parliamentary.Tab:
        return british_parliamentary.Tab(
            entrants=entrants,
            rounds=list_rounds(rounds, self.to_preliminary, schedule),
        )


@final
class BritishParliamentaryPreliminaryResult(DebateResult):
    __mapper_args__ = frozendict(
        polymorphic_identity=ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY,
    )

    speeches: Mapped[list[BritishParliamentarySpeech]] = relationship(
        order_by="BritishParliamentarySpeech.sequence",
        lazy="raise",
    )

    @classmethod
    def from_domain(
        cls,
        details: DebateDetails,
        result: british_parliamentary.PreliminaryResult,
    ) -> Self:
        return cls(
            debate_id=details.id,
            round_kind=details.round.kind,
            format=Format.BRITISH_PARLIAMENTARY,
            speeches=[
                BritishParliamentarySpeech(
                    team_id=details.teams[position].id,
                    sequence=sequence,
                    speaker_id=speech.speaker_id,
                    points=speech.points,
                )
                for position, pair in result.speeches.values.items()
                for sequence, speech in enumerate(pair, start=1)
            ],
        )

    def to_domain(
        self,
        positions: TeamPositions[Position],
    ) -> british_parliamentary.PreliminaryResult:
        speeches = []
        for position in Position:
            first, second = (
                speech.to_domain()
                for speech in self.speeches
                if speech.team_id == positions.team_ids[position]
            )
            speeches.append((first, second))
        return british_parliamentary.PreliminaryResult(
            speeches=ByPosition.in_order(Position, speeches),
        )


@final
class BritishParliamentaryEliminationResult(DebateResult):
    __mapper_args__ = frozendict(
        polymorphic_identity=ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION,
    )

    advancing_teams: Mapped[list[BritishParliamentaryAdvancingTeam]] = relationship(
        lazy="raise",
    )

    @classmethod
    def from_domain(
        cls,
        details: DebateDetails,
        result: british_parliamentary.EliminationResult,
    ) -> Self:
        return cls(
            debate_id=details.id,
            round_kind=details.round.kind,
            format=Format.BRITISH_PARLIAMENTARY,
            advancing_teams=[
                BritishParliamentaryAdvancingTeam(team_id=details.teams[position].id)
                for position in result.advancing
            ],
        )

    def to_domain(
        self,
        positions: TeamPositions[Position],
    ) -> british_parliamentary.EliminationResult:
        advancing_ids = {
            advancing_team.team_id for advancing_team in self.advancing_teams
        }
        return british_parliamentary.EliminationResult(
            frozenset(
                position
                for position, team_id in positions.team_ids.items()
                if team_id in advancing_ids
            ),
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
