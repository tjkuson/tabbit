from typing import Self
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas import speaker as db_schemas
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class SpeakerBase(BaseModel):
    name: NonBlankStr = Field(examples=["Jane Doe"])
    team_id: StrictPositiveInt64 = Field(examples=[42])
    institution_id: StrictPositiveInt64 | None = Field(
        description="The ID of the institution that the speaker is from.",
        examples=[42],
    )


@final
class SpeakerCreate(SpeakerBase):
    model_config = ConfigDict(extra="forbid")

    tag_ids: list[StrictPositiveInt64] = Field(default=[], examples=[[1, 2]])


@final
class Speaker(SpeakerBase):
    id: int = Field(examples=[42])
    tag_ids: list[int] = Field(examples=[[1, 2]])

    @classmethod
    def from_schema(cls, speaker: db_schemas.Speaker) -> Self:
        return cls(
            id=speaker.id,
            name=speaker.name,
            team_id=speaker.team_id,
            institution_id=speaker.institution_id,
            tag_ids=sorted(speaker.tag_ids),
        )


@final
class SpeakerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Jane Doe"])
    institution_id: StrictPositiveInt64 | MISSING | None = Field(
        default=MISSING,
        examples=[42],
    )
    tag_ids: list[StrictPositiveInt64] | MISSING = Field(
        default=MISSING,
        description="Every tag that the speaker is to have.",
        examples=[[1, 2]],
    )

    def to_schema(self) -> db_schemas.SpeakerPatch:
        changes = self.model_dump(exclude={"tag_ids"})
        if self.tag_ids is not MISSING:
            changes["tag_ids"] = frozenset(self.tag_ids)
        return db_schemas.SpeakerPatch(**changes)


@final
class ListSpeakersQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tournament_id: PositiveInt64
    team_id: PositiveInt64 | None = None
    tag_id: PositiveInt64 | None = None
