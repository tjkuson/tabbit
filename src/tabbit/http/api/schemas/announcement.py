from collections.abc import Mapping
from collections.abc import Sequence
from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator

from tabbit.debating import announcements
from tabbit.debating import panels
from tabbit.debating.announcements import DeletedTeam
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.rounds import DebateId
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.panel import Unplaced
from tabbit.http.api.schemas.positions import AnyPosition
from tabbit.http.api.schemas.positions import TeamIds
from tabbit.http.api.schemas.positions import team_ids_from_domain


@final
class AnnouncedJudge(BaseModel):
    """A judge on a debate, as people are told."""

    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(examples=[42])
    role: JudgeRole = Field(examples=[JudgeRole.CHAIR])


@final
class DrawnDebate(BaseModel):
    """Where a debate is, and who is in it and judges it, as it is drawn."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(examples=[42])
    room_name: NonBlankStr = Field(examples=["Room 4.209"])
    team_ids: TeamIds = Field(
        description="The ID of the team in each position, as in the debate itself.",
    )
    judges: list[AnnouncedJudge]

    @classmethod
    def from_domain(
        cls,
        debate_id: DebateId,
        debate: announcements.DrawnDebate,
    ) -> Self:
        return cls(
            debate_id=debate_id,
            room_name=debate.room_name,
            team_ids=team_ids_from_domain(debate.positions),
            judges=_judges_from_domain(debate.judge_roles),
        )

    def to_domain(self) -> announcements.DrawnDebate:
        return announcements.DrawnDebate(
            room_name=self.room_name,
            positions=self.team_ids.to_domain(),
            judge_roles=_judges_to_domain(self.judges),
        )


@final
class ShownDraw(BaseModel):
    """Where a draw's debates, teams, and judges are, as people were shown."""

    model_config = ConfigDict(extra="forbid")

    debates: list[DrawnDebate] = Field(
        description="Every debate in the draw that has not been forfeited.",
    )

    @field_validator("debates")
    @classmethod
    def check_for_repeats(cls, debates: list[DrawnDebate]) -> list[DrawnDebate]:
        if len({debate.debate_id for debate in debates}) < len(debates):
            raise ValueError("Each debate can only be announced once.")
        if len({debate.room_name for debate in debates}) < len(debates):
            raise ValueError("Each room can only have one debate.")
        team_ids = [
            team_id
            for debate in debates
            for team_id in debate.team_ids.to_domain().team_ids.values()
        ]
        if len(set(team_ids)) < len(team_ids):
            raise ValueError("Each team can only have one position.")
        judge_ids = [judge.judge_id for debate in debates for judge in debate.judges]
        if len(set(judge_ids)) < len(judge_ids):
            raise ValueError("Each judge can only be on one debate.")
        for debate in debates:
            roles = [judge.role for judge in debate.judges]
            if roles.count(JudgeRole.CHAIR) > 1:
                raise ValueError("Each debate can only have one chair.")
        return debates

    @classmethod
    def from_domain(
        cls,
        debates: Mapping[DebateId, announcements.DrawnDebate],
    ) -> Self:
        return cls(
            debates=[
                DrawnDebate.from_domain(debate_id, debate)
                for debate_id, debate in sorted(debates.items())
            ],
        )

    def to_domain(self) -> dict[DebateId, announcements.DrawnDebate]:
        return {
            DebateId(debate.debate_id): debate.to_domain() for debate in self.debates
        }


@final
class AnnouncedDebate(BaseModel):
    """Where a debate is, and who is in it and judges it, as people were told."""

    debate_id: int = Field(examples=[42])
    room_name: str = Field(examples=["Room 3.204"])
    team_ids: Mapping[AnyPosition, int | None] = Field(
        description=(
            "The ID of the team announced in each position, or null if it has been "
            "deleted since."
        ),
        examples=[{Side.PROPOSITION: 1, Side.OPPOSITION: 2}],
    )
    judges: list[AnnouncedJudge]

    @classmethod
    def from_domain(
        cls,
        debate_id: DebateId,
        debate: announcements.AnnouncedDebate,
    ) -> Self:
        return cls(
            debate_id=debate_id,
            room_name=debate.room_name,
            team_ids={
                position: None if team_id is DeletedTeam else team_id
                for position, team_id in debate.team_ids.items()
            },
            judges=_judges_from_domain(debate.judge_roles),
        )


@final
class Announcement(BaseModel):
    """Where a draw's debates, teams, and judges are, as people were told."""

    debates: list[AnnouncedDebate] = Field(
        description="The debates that people were told about.",
    )

    @classmethod
    def from_domain(cls, announcement: announcements.Announcement) -> Self:
        return cls(
            debates=[
                AnnouncedDebate.from_domain(debate_id, debate)
                for debate_id, debate in sorted(announcement.debates.items())
            ],
        )


@final
class ChangedDebate(BaseModel):
    """A debate as people were told about it, and as it is now."""

    announced: AnnouncedDebate
    now: DrawnDebate

    @classmethod
    def from_domain(
        cls,
        debate_id: DebateId,
        changed: announcements.ChangedDebate,
    ) -> Self:
        return cls(
            announced=AnnouncedDebate.from_domain(debate_id, changed.announced),
            now=DrawnDebate.from_domain(debate_id, changed.now),
        )


@final
class SeatInRoom(BaseModel):
    """A place on the panel of a debate, and the room that it is in."""

    type: Literal["seat"]
    debate_id: int = Field(examples=[42])
    room_name: str = Field(examples=["Room 3.204"])
    role: JudgeRole = Field(examples=[JudgeRole.CHAIR])


type PlaceInRoom = Annotated[SeatInRoom | Unplaced, Field(discriminator="type")]


@final
class MovedJudge(BaseModel):
    """A judge who is not where they were announced."""

    judge_id: int = Field(examples=[42])
    announced_place: PlaceInRoom
    place: PlaceInRoom


@final
class Changes(BaseModel):
    """What people have to be told for them to know a draw as it is now."""

    changed_debates: list[ChangedDebate] = Field(
        description=(
            "The debates that are in another room, have other teams, or have them in "
            "other positions, in order of ID."
        ),
    )
    called_off_debates: list[ChangedDebate] = Field(
        description=(
            "The debates that a team's withdrawal has made a forfeit, in order of ID."
        ),
    )
    unannounced_debates: list[DrawnDebate] = Field(
        description=(
            "The debates that people were not told about, in order of ID, such as one "
            "that was a forfeit until its team was put back."
        ),
    )
    moved_judges: list[MovedJudge] = Field(
        description="The judges who are in another place, in order of ID.",
    )

    @classmethod
    def from_domain(cls, changes: announcements.Changes) -> Self:
        return cls(
            changed_debates=[
                ChangedDebate.from_domain(debate_id, changed)
                for debate_id, changed in changes.changed_debates.items()
            ],
            called_off_debates=[
                ChangedDebate.from_domain(debate_id, called_off)
                for debate_id, called_off in changes.called_off_debates.items()
            ],
            unannounced_debates=[
                DrawnDebate.from_domain(debate_id, debate)
                for debate_id, debate in changes.unannounced_debates.items()
            ],
            moved_judges=[
                MovedJudge(
                    judge_id=judge_id,
                    announced_place=_place_from_domain(moved.announced_place),
                    place=_place_from_domain(moved.place),
                )
                for judge_id, moved in changes.moved_judges.items()
            ],
        )


def _judges_from_domain(
    judge_roles: Mapping[JudgeId, JudgeRole],
) -> list[AnnouncedJudge]:
    return [
        AnnouncedJudge(judge_id=judge_id, role=role)
        for judge_id, role in sorted(judge_roles.items())
    ]


def _judges_to_domain(judges: Sequence[AnnouncedJudge]) -> dict[JudgeId, JudgeRole]:
    return {JudgeId(judge.judge_id): judge.role for judge in judges}


def _place_from_domain(
    place: announcements.SeatInRoom | panels.Unplaced,
) -> PlaceInRoom:
    match place:
        case announcements.SeatInRoom(seat=seat, room_name=room_name):
            return SeatInRoom(
                type="seat",
                debate_id=seat.debate_id,
                room_name=room_name,
                role=seat.role,
            )
        case panels.Unplaced():
            return Unplaced(type="unplaced")
        case _:  # pragma: no cover
            assert_never(place)
