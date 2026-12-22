from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator

from tabbit.debating import announcements
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import Seat
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.panel import Place


@final
class AnnouncedJudge(BaseModel):
    """A judge on a debate, as people are told."""

    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(
        description="The judge ID.",
        examples=[42],
    )
    role: JudgeRole = Field(
        description="What the judge does in the debate.",
        examples=[JudgeRole.CHAIR],
    )


@final
class AnnouncedDebate(BaseModel):
    """Where a debate is and who judges it, as people are told."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(
        description="The debate ID.",
        examples=[42],
    )
    room_name: NonBlankStr = Field(
        description="The name of the room that the debate is in.",
        examples=["Room 3.204"],
    )
    judges: list[AnnouncedJudge] = Field(
        description="The judges on the debate.",
    )


@final
class Announcement(BaseModel):
    """Where a draw's debates and judges are, as people are told."""

    model_config = ConfigDict(extra="forbid")

    debates: list[AnnouncedDebate] = Field(
        min_length=1,
        description="Every debate in the draw.",
    )

    @field_validator("debates")
    @classmethod
    def check_for_repeats(cls, debates: list[AnnouncedDebate]) -> list[AnnouncedDebate]:
        if len({debate.debate_id for debate in debates}) < len(debates):
            raise ValueError("Each debate can only be announced once.")
        judge_ids = [judge.judge_id for debate in debates for judge in debate.judges]
        if len(set(judge_ids)) < len(judge_ids):
            raise ValueError("Each judge can only be on one debate.")
        return debates

    @classmethod
    def from_domain(cls, announcement: announcements.Announcement) -> Self:
        return cls(
            debates=[
                AnnouncedDebate(
                    debate_id=debate_id,
                    room_name=announcement.room_names[debate_id],
                    judges=[
                        AnnouncedJudge(
                            judge_id=judge_id,
                            role=announcement.seats[judge_id].role,
                        )
                        for judge_id in announcement.judges_on(debate_id)
                    ],
                )
                for debate_id in sorted(announcement.room_names)
            ],
        )

    def to_domain(self) -> announcements.Announcement:
        return announcements.Announcement(
            room_names={
                DebateId(debate.debate_id): debate.room_name for debate in self.debates
            },
            seats={
                JudgeId(judge.judge_id): Seat(
                    debate_id=DebateId(debate.debate_id),
                    role=judge.role,
                )
                for debate in self.debates
                for judge in debate.judges
            },
        )


@final
class MovedDebate(BaseModel):
    """A debate still to be held that is not in the room announced for it."""

    model_config = ConfigDict(extra="forbid")

    debate_id: StrictPositiveInt64 = Field(
        description="The debate ID.",
        examples=[42],
    )
    announced_room_name: NonBlankStr = Field(
        description="The name of the room that was announced.",
        examples=["Room 3.204"],
    )
    room_name: NonBlankStr = Field(
        description="The name of the room that the debate is in.",
        examples=["Room 4.209"],
    )


@final
class MovedJudge(BaseModel):
    """A judge who is not where they were announced."""

    model_config = ConfigDict(extra="forbid")

    judge_id: StrictPositiveInt64 = Field(
        description="The judge ID.",
        examples=[42],
    )
    announced_place: Place = Field(description="Where the judge was announced.")
    place: Place = Field(description="Where the judge is.")


@final
class Changes(BaseModel):
    """What people have to be told for them to know a draw as it is now."""

    model_config = ConfigDict(extra="forbid")

    moved_debates: list[MovedDebate] = Field(
        description="The debates that are in another room, in order of ID.",
    )
    moved_judges: list[MovedJudge] = Field(
        description="The judges who are in another place, in order of ID.",
    )

    def to_domain(self) -> announcements.Changes:
        return announcements.Changes(
            moved_debates=[
                announcements.MovedDebate(
                    debate_id=DebateId(debate.debate_id),
                    announced_room_name=debate.announced_room_name,
                    room_name=debate.room_name,
                )
                for debate in self.moved_debates
            ],
            moved_judges=[
                announcements.MovedJudge(
                    judge_id=JudgeId(judge.judge_id),
                    announced_place=judge.announced_place.to_domain(),
                    place=judge.place.to_domain(),
                )
                for judge in self.moved_judges
            ],
        )

    @classmethod
    def from_domain(cls, changes: announcements.Changes) -> Self:
        return cls(
            moved_debates=[
                MovedDebate(
                    debate_id=debate.debate_id,
                    announced_room_name=debate.announced_room_name,
                    room_name=debate.room_name,
                )
                for debate in changes.moved_debates
            ],
            moved_judges=[
                MovedJudge(
                    judge_id=judge.judge_id,
                    announced_place=Place.from_domain(judge.announced_place),
                    place=Place.from_domain(judge.place),
                )
                for judge in changes.moved_judges
            ],
        )
