"""Types for form fields that several pages share."""

from typing import Annotated
from typing import final

from pydantic import BaseModel
from pydantic import BeforeValidator
from pydantic import ConfigDict

from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import Seat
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
