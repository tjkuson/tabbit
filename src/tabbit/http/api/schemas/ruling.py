"""The results of debates that no panel decided, in every format."""

from typing import Literal
from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator

from tabbit.debating import rulings
from tabbit.http.api.schemas.fields import DebateRevision
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class Ruling(BaseModel):
    """What the adjudication core decided about a debate that no panel did.

    Use this if the debate was not held or finished, or if its ballots are lost. Nobody
    gets any points for speaking.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["ruling"]
    revision: DebateRevision
    winning_team_ids: list[StrictPositiveInt64] = Field(
        description=(
            "The IDs of the teams that win, or that advance from an elimination debate. "
            "If nobody wins a preliminary debate, it does not count for its teams. "
            "Nobody can win one in British Parliamentary, which ranks teams instead."
        ),
        examples=[[42]],
    )
    reason: NonBlankStr = Field(examples=["The opposition did not come."])

    @field_validator("winning_team_ids")
    @classmethod
    def check_for_repeats(cls, winning_team_ids: list[int]) -> list[int]:
        if len(set(winning_team_ids)) < len(winning_team_ids):
            raise ValueError("A team can only win once.")
        return winning_team_ids

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, ruling: rulings.Ruling, revision: int) -> Self:
        return cls(
            type="ruling",
            revision=revision,
            winning_team_ids=sorted(ruling.winning_team_ids),
            reason=ruling.reason,
        )

    def to_domain(self) -> rulings.Ruling:
        return rulings.Ruling(
            winning_team_ids=frozenset(self.winning_team_ids),
            reason=self.reason,
        )


@final
class RuledTeamResult(BaseModel):
    type: Literal["ruling"]
    team_id: int = Field(examples=[42])
    has_won: bool = Field(description="In an elimination debate, whether it advances.")

    @classmethod
    def from_domain(cls, team_id: int, result: rulings.RuledTeamResult) -> Self:
        return cls(type="ruling", team_id=team_id, has_won=result.has_won)
