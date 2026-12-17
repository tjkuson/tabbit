from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class InstitutionBase(BaseModel):
    """Shared institution properties."""

    name: NonBlankStr = Field(
        description="The name of the institution.",
        examples=["Manchester Debating Union"],
    )
    tournament_id: StrictPositiveInt64 = Field(
        description="The tournament ID.",
        examples=[42],
    )


@final
class InstitutionCreate(InstitutionBase):
    model_config = ConfigDict(extra="forbid")


@final
class Institution(InstitutionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The institution ID.",
        examples=[42],
    )


@final
class InstitutionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated name of the institution; not updated if unset.",
        examples=["Manchester Debating Union"],
    )


@final
class ListInstitutionsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for institution.",
    )
    tournament_id: PositiveInt64 | None = Field(
        default=None,
        description="Optional tournament ID filter to search for an institution.",
    )
