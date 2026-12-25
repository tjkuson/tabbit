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
    name: NonBlankStr = Field(examples=["Former teammate"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])
    level: ConflictLevel = Field(
        description=(
            "Whether a judge who has a conflict of this kind should not sit with it "
            "at all, or only if nobody better is free. Either way, the conflict can "
            "be accepted."
        ),
        examples=[ConflictLevel.AVOID],
    )


@final
class ConflictKindCreate(ConflictKindBase):
    model_config = ConfigDict(extra="forbid")


@final
class ConflictKind(ConflictKindBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])


@final
class ConflictKindPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Former teammate"])
    level: ConflictLevel | MISSING = Field(
        default=MISSING,
        examples=[ConflictLevel.AVOID],
    )


@final
class ListConflictKindsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Only names that contain this text, ignoring case.",
    )
    tournament_id: PositiveInt64 | None = None
