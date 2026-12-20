from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating.judges import ConflictLevel
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class ConflictKindBase(BaseModel):
    """Shared conflict kind properties."""

    name: NonBlankStr = Field(
        description="The name of the kind of conflict.",
        examples=["Former teammate"],
    )
    tournament_id: StrictPositiveInt64 = Field(
        description="The tournament ID.",
        examples=[42],
    )
    level: ConflictLevel = Field(
        description=(
            "Whether a judge who has this kind of conflict with a speaker should not "
            "judge them at all, or only if nobody better is free. Either way, the "
            "judge can be put on the speaker's debate if the conflict is accepted."
        ),
        examples=[ConflictLevel.AVOID],
    )


@final
class ConflictKindCreate(ConflictKindBase):
    model_config = ConfigDict(extra="forbid")


@final
class ConflictKind(ConflictKindBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The conflict kind ID.",
        examples=[42],
    )


@final
class ConflictKindPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description=("The updated name of the kind of conflict; not updated if unset."),
        examples=["Former teammate"],
    )
    level: ConflictLevel | MISSING = Field(
        default=MISSING,
        description="The updated level; not updated if unset.",
        examples=[ConflictLevel.AVOID],
    )


@final
class ListConflictKindsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for kind of conflict.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for a kind of conflict.",
    )
