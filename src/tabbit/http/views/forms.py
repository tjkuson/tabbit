from collections.abc import Mapping
from typing import Annotated
from typing import final

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from pydantic import BeforeValidator
from pydantic import ConfigDict
from pydantic import Json
from pydantic import ValidationError

from tabbit.debating.debates import DebateId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import Seat
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas.fields import NonNegativeInt64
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


@final
class ShownSeat(BaseModel):
    """A judge's seat as a page showed it, which a form sends back unchanged."""

    model_config = ConfigDict(extra="forbid")

    judge_id: PositiveInt64
    debate_id: PositiveInt64
    role: JudgeRole

    def to_domain(self) -> Seat:
        return Seat(debate_id=DebateId(self.debate_id), role=self.role)


@final
class ShownDebate(BaseModel):
    """A debate at the revision that a page showed, which a form sends back unchanged."""

    model_config = ConfigDict(extra="forbid")

    debate_id: PositiveInt64
    revision: NonNegativeInt64


@final
class DeleteDrawForm(BaseModel):
    """The draw that the director chose to delete, as the page showed it."""

    model_config = ConfigDict(extra="forbid")

    debates: list[Json[ShownDebate]]

    def check_draw(self, revisions: Mapping[int, int]) -> None:
        """Check that the draw is still as the page showed it.

        `revisions` has the revision of each debate in the draw now, by its ID.

        Raises:
            TabbitOtherDrawError: If it is not.
        """
        shown = {debate.debate_id: debate.revision for debate in self.debates}
        if shown != revisions:
            raise TabbitOtherDrawError


async def read_nested_form[Draft: BaseModel](
    request: Request,
    kind: type[Draft],
) -> Draft:
    """Read a form whose field names are paths, such as `ballots.1.is_absent`.

    Raises:
        RequestValidationError: If the page could not have sent the fields.
    """
    form = await request.form()
    try:
        return kind.model_validate(_nest(form))
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


def _nest[Value](fields: Mapping[str, Value]) -> dict[str, object]:
    groups: dict[str, dict[str, Value]] = {}
    for name, value in fields.items():
        first, _, rest = name.partition(".")
        groups.setdefault(first, {})[rest] = value
    return {
        name: group[""] if "" in group else _nest(group)
        for name, group in groups.items()
    }
