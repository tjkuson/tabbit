"""The form for choosing which rooms or judges are available for a round."""

import enum
from collections.abc import Collection
from collections.abc import Iterable
from dataclasses import dataclass
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.schemas.round import RoundDetails
from tabbit.http.api.schemas.fields import PositiveInt64


@final
class Ticks(enum.StrEnum):
    """Which choices start out ticked."""

    SAVED = "saved"
    ALL = "all"
    NONE = "none"

    def choose(self, every: Collection[int], saved: Collection[int]) -> Collection[int]:
        match self:
            case Ticks.SAVED:
                return saved
            case Ticks.ALL:
                return every
            case Ticks.NONE:
                return []
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True)
class Choice:
    """A room or judge that can be ticked."""

    id: int
    label: str


@final
class Rounds(enum.StrEnum):
    """Which rounds to change."""

    THIS = "this"
    THIS_AND_LATER = "this_and_later"


@final
class AvailabilityForm(BaseModel):
    """The IDs that are ticked, and those available when the page was opened."""

    model_config = ConfigDict(extra="forbid")

    available_before: list[PositiveInt64] = []
    available: list[PositiveInt64] = []
    rounds: Rounds

    def changes(self) -> dict[int, bool]:
        """Give only what the user changed, so that an old page undoes nothing else."""
        added = set(self.available) - set(self.available_before)
        removed = set(self.available_before) - set(self.available)
        return dict.fromkeys(added, True) | dict.fromkeys(removed, False)

    def round_ids(
        self,
        current: RoundDetails,
        every: Iterable[RoundDetails],
    ) -> list[int]:
        match self.rounds:
            case Rounds.THIS:
                return [current.id]
            case Rounds.THIS_AND_LATER:
                return [
                    round_.id for round_ in every if round_.sequence >= current.sequence
                ]
            case _:  # pragma: no cover
                assert_never(self.rounds)
