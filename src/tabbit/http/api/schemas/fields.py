from typing import Annotated

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict
from pydantic import StringConstraints

# SQLite stores integers in at most 64 bits.
type PositiveInt64 = Annotated[int, Field(ge=1, le=2**63 - 1)]
type StrictPositiveInt64 = Annotated[PositiveInt64, Strict()]
type NonNegativeInt64 = Annotated[int, Field(ge=0, le=2**63 - 1)]
type StrictNonNegativeInt64 = Annotated[NonNegativeInt64, Strict()]
type NonBlankStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offset: int = Field(default=0, ge=0, le=2**63 - 1)
    limit: int = Field(default=100, ge=0, le=2**63 - 1)
