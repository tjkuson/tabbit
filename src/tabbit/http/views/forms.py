"""Types for form fields that several pages share."""

from typing import Annotated

from pydantic import BeforeValidator

from tabbit.http.api.schemas.fields import PositiveInt64


def _read_institution(value: object) -> object:
    """Read the choice of no institution, which differs from making no choice."""
    if value == "none":
        return None
    else:
        return value


type InstitutionChoice = Annotated[
    PositiveInt64 | None,
    BeforeValidator(_read_institution),
]
