import enum
from dataclasses import dataclass
from typing import final

from tabbit.exceptions import TabbitError


@final
class RoundKind(enum.Enum):
    """A preliminary round counts towards the standings that decide who breaks."""

    PRELIMINARY = "preliminary"
    ELIMINATION = "elimination"


@final
class Adjudication(enum.Enum):
    """Whether teams hear the result and the reasons at the end of their debate."""

    OPEN = "open"
    CLOSED = "closed"


@final
class TabbitRoundFinishedError(TabbitError):
    pass


@final
class TabbitOtherDrawError(TabbitError):
    pass


@final
class TabbitEliminationRoundError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True)
class Progress:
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
