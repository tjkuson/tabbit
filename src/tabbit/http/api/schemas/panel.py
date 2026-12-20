from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import RootModel
from pydantic import field_validator
from pydantic import model_validator

from tabbit.database.schemas import judge as db_schemas
from tabbit.debating import judges
from tabbit.debating import panels
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import ConflictReason
from tabbit.http.api.schemas.conflict import InstitutionConflictReason
from tabbit.http.api.schemas.conflict import SameInstitutionReason
from tabbit.http.api.schemas.conflict import SpeakerConflictReason
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class Seat(BaseModel):
    """A place on the panel of a debate."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["seat"]
    debate_id: StrictPositiveInt64 = Field(
        description="The debate ID.",
        examples=[42],
    )
    role: JudgeRole = Field(
        description="What the judge does in the debate.",
        examples=[JudgeRole.CHAIR],
    )

    def to_domain(self) -> panels.Seat:
        return panels.Seat(debate_id=panels.DebateId(self.debate_id), role=self.role)


@final
class Unplaced(BaseModel):
    """The place of a judge who is on no debate in the round."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["unplaced"]

    def to_domain(self) -> panels.Unplaced:
        return panels.Unplaced()


@final
class Place(RootModel[Annotated[Seat | Unplaced, Field(discriminator="type")]]):
    """Where a judge is in a round."""

    @classmethod
    def from_domain(cls, place: panels.Place) -> Self:
        match place:
            case panels.Seat(debate_id=debate_id, role=role):
                return cls(Seat(type="seat", debate_id=debate_id, role=role))
            case panels.Unplaced():
                return cls(Unplaced(type="unplaced"))
            case _:  # pragma: no cover
                assert_never(place)

    def to_domain(self) -> panels.Place:
        return self.root.to_domain()


@final
class AcceptedConflict(BaseModel):
    """A conflict that a judge is allowed to sit in spite of."""

    model_config = ConfigDict(extra="forbid")

    speaker_id: StrictPositiveInt64 = Field(
        description="The speaker ID.",
        examples=[42],
    )
    level: ConflictLevel = Field(
        description="The level of the conflict that is accepted.",
        examples=[ConflictLevel.NEVER],
    )
    reason: ConflictReason = Field(description="Where the conflict comes from.")

    def to_domain(self) -> panels.AcceptedConflict:
        match self.reason:
            case SameInstitutionReason(institution_id=institution_id):
                reason = judges.SameInstitution(institution_id=institution_id)
            case InstitutionConflictReason(
                institution_id=institution_id,
                kind_id=kind_id,
            ):
                reason = judges.InstitutionConflict(
                    institution_id=institution_id,
                    kind_id=kind_id,
                )
            case SpeakerConflictReason(kind_id=kind_id):
                reason = judges.SpeakerConflict(
                    speaker_id=self.speaker_id,
                    kind_id=kind_id,
                )
            case _:  # pragma: no cover
                assert_never(self.reason)
        return panels.AcceptedConflict(
            speaker_id=self.speaker_id,
            reason=reason,
            level=self.level,
        )


@final
class AcceptedConflicts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflicts: list[AcceptedConflict] = Field(
        min_length=1,
        description=(
            "Conflicts that the judge has with speakers in the debate, as they are now."
        ),
    )


@final
class JudgeMove(BaseModel):
    """A judge leaving one place for another."""

    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(
        description="The judge ID.",
        examples=[42],
    )
    origin: Place = Field(
        description=(
            "Where the judge is. If they are somewhere else, nobody is moved."
        ),
    )
    destination: Place = Field(description="Where the judge goes.")
    accepting: list[AcceptedConflict] = Field(
        default=[],
        description=(
            "Every conflict that the judge has with speakers in the debate that "
            "they join, as it is now. A judge who stays on their debate, or goes to "
            "none, accepts nothing."
        ),
    )

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        """Build the domain object, which raises an error if a rule is broken."""
        self.to_domain()
        return self

    def to_domain(self) -> panels.Move:
        return panels.Move(
            origin=self.origin.to_domain(),
            destination=self.destination.to_domain(),
            accepting=[accepted.to_domain() for accepted in self.accepting],
        )


@final
class JudgeMoves(BaseModel):
    model_config = ConfigDict(extra="forbid")

    moves: list[JudgeMove] = Field(
        min_length=1,
        description=(
            "The move of each judge who moves. Two judges swap if each is given the "
            "other's place."
        ),
    )

    @field_validator("moves")
    @classmethod
    def check_for_repeats(cls, moves: list[JudgeMove]) -> list[JudgeMove]:
        if len({move.judge_id for move in moves}) < len(moves):
            raise ValueError("Each judge can only make one move.")
        return moves

    def to_domain(self) -> dict[judges.JudgeId, panels.Move]:
        return {judges.JudgeId(move.judge_id): move.to_domain() for move in self.moves}


@final
class CurrentPlace(BaseModel):
    """Where a judge is, when that is not where a move said."""

    judge_id: int = Field(
        description="The judge ID.",
        examples=[42],
    )
    place: Place = Field(description="Where the judge is.")


@final
class JudgePlace(BaseModel):
    """Where a judge is in a round, and their conflicts with speakers in that debate."""

    judge_id: int = Field(
        description="The judge ID.",
        examples=[42],
    )
    is_available: bool = Field(
        description="Whether the judge can judge in the round.",
    )
    place: Place = Field(description="Where the judge is.")
    accepted_conflicts: list[Conflict] = Field(
        description="The conflicts that were accepted for the judge's seat.",
    )
    unaccepted_conflicts: list[Conflict] = Field(
        description=(
            "The conflicts that have not been accepted, such as one that was "
            "recorded after the judge was put on the debate."
        ),
    )

    @classmethod
    def from_schema(cls, judge_place: db_schemas.JudgePlace) -> Self:
        return cls(
            judge_id=judge_place.judge.id,
            is_available=judge_place.is_available,
            place=Place.from_domain(judge_place.place),
            accepted_conflicts=[
                Conflict.from_domain(conflict)
                for conflict in judge_place.accepted_conflicts
            ],
            unaccepted_conflicts=[
                Conflict.from_domain(conflict)
                for conflict in judge_place.unaccepted_conflicts
            ],
        )
