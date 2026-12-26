from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator

from tabbit.database.schemas import judge as db_schemas
from tabbit.debating import judges
from tabbit.debating import panels
from tabbit.debating.judges import Availability
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import ConflictWithJudgeReason
from tabbit.http.api.schemas.conflict import ConflictWithSpeakerReason
from tabbit.http.api.schemas.conflict import conflict_from_domain
from tabbit.http.api.schemas.conflict import reason_with_judge_from_domain
from tabbit.http.api.schemas.conflict import reason_with_speaker_from_domain
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class Seat(BaseModel):
    """A place on the panel of a debate."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["seat"]
    debate_id: StrictPositiveInt64 = Field(examples=[42])
    role: JudgeRole = Field(examples=[JudgeRole.CHAIR])

    @classmethod
    def from_domain(cls, seat: panels.Seat) -> Self:
        return cls(type="seat", debate_id=seat.debate_id, role=seat.role)

    def to_domain(self) -> panels.Seat:
        return panels.Seat(debate_id=panels.DebateId(self.debate_id), role=self.role)


@final
class Unplaced(BaseModel):
    """The place of a judge who is on no debate in the round."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["unplaced"]

    def to_domain(self) -> panels.Unplaced:
        return panels.Unplaced()


type Place = Annotated[Seat | Unplaced, Field(discriminator="type")]


def place_from_domain(place: panels.Place) -> Place:
    match place:
        case panels.Seat():
            return Seat.from_domain(place)
        case panels.Unplaced():
            return Unplaced(type="unplaced")
        case _:  # pragma: no cover
            assert_never(place)


@final
class AcceptedConflictWithSpeaker(BaseModel):
    """A conflict with a speaker that a judge is allowed to sit in spite of."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["with_speaker"]
    speaker_id: StrictPositiveInt64 = Field(examples=[42])
    level: ConflictLevel = Field(examples=[ConflictLevel.NEVER])
    reason: ConflictWithSpeakerReason

    @classmethod
    def from_domain(cls, accepted: panels.AcceptedConflictWithSpeaker) -> Self:
        return cls(
            type="with_speaker",
            speaker_id=accepted.speaker_id,
            level=accepted.level,
            reason=reason_with_speaker_from_domain(accepted.reason),
        )

    def to_domain(self) -> panels.AcceptedConflictWithSpeaker:
        return panels.AcceptedConflictWithSpeaker(
            speaker_id=self.speaker_id,
            reason=self.reason.to_domain(),
            level=self.level,
        )


@final
class AcceptedConflictWithJudge(BaseModel):
    """A conflict with another judge that a judge is allowed to sit in spite of."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["with_judge"]
    other_judge_id: StrictPositiveInt64 = Field(examples=[43])
    level: ConflictLevel = Field(examples=[ConflictLevel.NEVER])
    reason: ConflictWithJudgeReason

    @classmethod
    def from_domain(cls, accepted: panels.AcceptedConflictWithJudge) -> Self:
        return cls(
            type="with_judge",
            other_judge_id=accepted.other_judge_id,
            level=accepted.level,
            reason=reason_with_judge_from_domain(accepted.reason),
        )

    def to_domain(self) -> panels.AcceptedConflictWithJudge:
        return panels.AcceptedConflictWithJudge(
            other_judge_id=judges.JudgeId(self.other_judge_id),
            reason=self.reason.to_domain(),
            level=self.level,
        )


type AcceptedConflict = Annotated[
    AcceptedConflictWithSpeaker | AcceptedConflictWithJudge,
    Field(discriminator="type"),
]


def accepted_conflict_from_domain(
    accepted: panels.AcceptedConflict,
) -> AcceptedConflict:
    match accepted:
        case panels.AcceptedConflictWithSpeaker():
            return AcceptedConflictWithSpeaker.from_domain(accepted)
        case panels.AcceptedConflictWithJudge():
            return AcceptedConflictWithJudge.from_domain(accepted)
        case _:  # pragma: no cover
            assert_never(accepted)


@final
class AcceptedConflicts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflicts: list[AcceptedConflict] = Field(
        min_length=1,
        description=(
            "Conflicts that the judge has with speakers or other judges in the "
            "debate, as they are now."
        ),
    )


@final
class JudgeMove(BaseModel):
    """A judge leaving one place for another."""

    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(examples=[42])
    origin: Place = Field(
        description=(
            "Where the judge is. If they are somewhere else, nobody is moved."
        ),
    )
    destination: Place
    accepting: list[AcceptedConflict] = Field(
        default=[],
        description=(
            "Every conflict that the judge would have in the debate that they join, "
            "with its speakers and with the other judges on it, as it is now. A "
            "judge who stays on their debate, or goes to none, accepts nothing."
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
            accepting=frozenset(accepted.to_domain() for accepted in self.accepting),
        )


@final
class JudgeMoves(BaseModel):
    model_config = ConfigDict(extra="forbid")

    moves: list[JudgeMove] = Field(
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

    judge_id: int = Field(examples=[42])
    place: Place


@final
class JudgePlace(BaseModel):
    """Where a judge is in a round, and the conflicts that they have in that debate."""

    judge_id: int = Field(examples=[42])
    availability: Availability = Field(examples=[Availability.AVAILABLE])
    score: int = Field(description="The judge's score in the round.", examples=[7])
    place: Place
    accepted_conflicts: list[Conflict]
    unaccepted_conflicts: list[Conflict]

    @classmethod
    def from_schema(cls, judge_place: db_schemas.JudgePlace) -> Self:
        return cls(
            judge_id=judge_place.judge.id,
            availability=judge_place.availability,
            score=judge_place.score_in_round,
            place=place_from_domain(judge_place.place),
            accepted_conflicts=[
                conflict_from_domain(conflict)
                for conflict in judge_place.accepted_conflicts
            ],
            unaccepted_conflicts=[
                conflict_from_domain(conflict)
                for conflict in judge_place.unaccepted_conflicts
            ],
        )
