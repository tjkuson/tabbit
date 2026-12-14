from typing import Annotated
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StringConstraints

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page

type Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+$")]


class TournamentBase(BaseModel):
    """Shared tournament properties."""

    name: NonBlankStr = Field(
        description="The name of the tournament.",
        examples=["World Universities Debating Championships 2025"],
    )
    abbreviation: NonBlankStr | None = Field(
        default=None,
        description="The abbreviated name of the tournament.",
        examples=["WUDC 2025"],
    )


class TournamentID(BaseModel):
    id: int = Field(
        description="The tournament ID.",
        examples=[42],
    )


@final
class TournamentCreate(TournamentBase):
    model_config = ConfigDict(extra="forbid")

    slug: Slug = Field(
        description=(
            "URL-friendly identifier for the tournament, using only the letters a to "
            "z and the digits 0 to 9. Must be unique."
        ),
        examples=["eudc2025", "oxfordiv2025"],
    )


@final
class Tournament(TournamentBase, TournamentID):
    model_config = ConfigDict(from_attributes=True)

    slug: str = Field(
        description="URL-friendly identifier for the tournament.",
        examples=["eudc2025", "oxfordiv2025"],
    )


@final
class TournamentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        description="The updated name of the tournament; not updated if unset.",
        examples=["World Universities Debating Championships 2025"],
    )
    abbreviation: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        description="The abbreviated name of the tournament; not updated if unset.",
        examples=["WUDC 2025"],
    )
    slug: Slug | MISSING = Field(
        default=MISSING,
        description="URL-friendly identifier for the tournament; not updated if unset.",
        examples=["eudc2025", "oxfordiv2025"],
    )


@final
class ListTournamentsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for tournaments.",
    )
