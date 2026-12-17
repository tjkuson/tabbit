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
    """Shared speaker properties."""

    name: NonBlankStr = Field(
        description="The full name of the speaker.",
        examples=["Jane Doe"],
    )
    team_id: StrictPositiveInt64 = Field(
        description="The team ID.",
        examples=[42],
    )
    institution_id: StrictPositiveInt64 | None = Field(
        description=(
            "The ID of the institution that the speaker is from, or null if they are "
            "not from one."
        ),
        examples=[42],
    )


@final
class SpeakerCreate(SpeakerBase):
    model_config = ConfigDict(extra="forbid")


@final
class Speaker(SpeakerBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The speaker ID.",
        examples=[42],
    )


@final
class SpeakerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated full name of the speaker; not updated if unset.",
        examples=["Jane Doe"],
    )
    institution_id: StrictPositiveInt64 | MISSING | None = Field(
        default=MISSING,
        description=(
            "The ID of the institution that the speaker is from; not updated if unset."
        ),
        examples=[42],
    )


@final
class ListSpeakersQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for speaker.",
    )
    team_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional team ID filter to search for a speaker.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for a speaker.",
    )
