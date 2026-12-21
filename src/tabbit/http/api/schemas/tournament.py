from typing import Annotated
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StringConstraints

from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import Page

type Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+$")]


@final
class TournamentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr = Field(
        description="The name of the tournament.",
        examples=["World Universities Debating Championships 2025"],
    )
    abbreviation: NonBlankStr | None = Field(
        default=None,
        description="The abbreviated name of the tournament.",
        examples=["WUDC 2025"],
    )
    slug: Slug = Field(
        description=(
            "URL-friendly identifier for the tournament, using only the letters a to "
            "z and the digits 0 to 9. Must be unique."
        ),
        examples=["eudc2025", "oxfordiv2025"],
    )
    same_institution_rule: SameInstitutionRule = Field(
        default=SameInstitutionRule.NEVER,
        description=(
            "Whether a judge should not judge a speaker from their own institution "
            "at all, should judge them only if nobody better is free, or it does not "
            "matter."
        ),
        examples=[SameInstitutionRule.NEVER],
    )
    panel_institution_rule: PanelInstitutionRule = Field(
        default=PanelInstitutionRule.AVOID,
        description=(
            "Whether two judges who share an institution should not be on a debate "
            "together at all, should be only if nobody better is free, or it does "
            "not matter. They share an institution if each of them is from it, or "
            "has a conflict with it."
        ),
        examples=[PanelInstitutionRule.AVOID],
    )


@final
class Tournament(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(
        description="The tournament ID.",
        examples=[42],
    )
    name: str = Field(
        description="The name of the tournament.",
        examples=["World Universities Debating Championships 2025"],
    )
    abbreviation: str | None = Field(
        description="The abbreviated name of the tournament.",
        examples=["WUDC 2025"],
    )
    slug: str = Field(
        description="URL-friendly identifier for the tournament.",
        examples=["eudc2025", "oxfordiv2025"],
    )
    same_institution_rule: SameInstitutionRule = Field(
        description=(
            "Whether a judge should not judge a speaker from their own institution "
            "at all, should judge them only if nobody better is free, or it does not "
            "matter."
        ),
        examples=[SameInstitutionRule.NEVER],
    )
    panel_institution_rule: PanelInstitutionRule = Field(
        description=(
            "Whether two judges who share an institution should not be on a debate "
            "together at all, should be only if nobody better is free, or it does "
            "not matter. They share an institution if each of them is from it, or "
            "has a conflict with it."
        ),
        examples=[PanelInstitutionRule.AVOID],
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
    same_institution_rule: SameInstitutionRule | MISSING = Field(
        default=MISSING,
        description=(
            "The updated rule for judges and speakers from the same institution; not "
            "updated if unset."
        ),
        examples=[SameInstitutionRule.AVOID],
    )
    panel_institution_rule: PanelInstitutionRule | MISSING = Field(
        default=MISSING,
        description=(
            "The updated rule for two judges who share an institution; not updated "
            "if unset."
        ),
        examples=[PanelInstitutionRule.IGNORE],
    )


@final
class ListTournamentsQuery(Page):
    name: str | None = Field(
        default=None,
        description="Optional name filter to search for tournaments.",
    )
