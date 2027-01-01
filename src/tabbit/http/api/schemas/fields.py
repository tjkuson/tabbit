from typing import Annotated
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict
from pydantic import StringConstraints

# SQLite stores integers in at most 64 bits.
type PositiveInt64 = Annotated[int, Field(ge=1, le=2**63 - 1)]
type StrictPositiveInt64 = Annotated[PositiveInt64, Strict()]
# A break's whole bracket is worked out from its size, so it has a sensible limit.
type BreakSize = Annotated[int, Field(ge=1, le=1024)]
type StrictBreakSize = Annotated[BreakSize, Strict()]
type NonNegativeInt64 = Annotated[int, Field(ge=0, le=2**63 - 1)]
type StrictNonNegativeInt64 = Annotated[NonNegativeInt64, Strict()]
type NonBlankStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
# This is not a `type` alias because Pydantic would not combine it with the limits that
# a field adds.
HalfMark = Annotated[
    float,
    Strict(),
    Field(multiple_of=0.5, allow_inf_nan=False),
]
type DebateRevision = Annotated[
    StrictNonNegativeInt64,
    Field(
        description="The debate's `revision` when you read it.",
        examples=[0],
    ),
]


@final
class InTournament(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tournament_id: PositiveInt64
