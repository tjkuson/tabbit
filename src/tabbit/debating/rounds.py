"""The rules for how far a round has got."""

from dataclasses import dataclass
from typing import final

from tabbit.exceptions import TabbitError


@final
class TabbitRoundFinishedError(TabbitError):
    pass


@final
class TabbitOtherDrawError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True)
class Progress:
    """How many debates a round has, and how many of them have a ballot."""

    debates: int
    ballots: int

    @property
    def is_drawn(self) -> bool:
        return self.debates > 0

    @property
    def missing_ballots(self) -> int:
        return self.debates - self.ballots

    @property
    def is_finished(self) -> bool:
        return self.is_drawn and self.missing_ballots == 0
