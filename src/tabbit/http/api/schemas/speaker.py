from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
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


@final
class Speaker(SpeakerBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])


@final
class SpeakerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Jane Doe"])
    institution_id: StrictPositiveInt64 | MISSING | None = Field(
        default=MISSING,
        examples=[42],
    )


@final
class ListSpeakersQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    team_id: PositiveInt64 | None = None
    tournament_id: PositiveInt64 | None = None
