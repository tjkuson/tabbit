from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictPositiveInt64


class TagBase(BaseModel):
    name: NonBlankStr = Field(
        examples=[
            "Novice",
            "English as a Second Language",
        ],
    )
    tournament_id: StrictPositiveInt64 = Field(examples=[42])


@final
class TagCreate(TagBase):
    model_config = ConfigDict(extra="forbid")


@final
class Tag(TagBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[42])


@final
class TagPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Expert"])
