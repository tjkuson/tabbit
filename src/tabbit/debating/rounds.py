import enum
from collections.abc import Iterable
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from typing import NewType
from typing import final

from tabbit.exceptions import TabbitError

DebateId = NewType("DebateId", int)


@final
@dataclass(frozen=True, slots=True)
class DebateInRound:
    round_id: int
    debate_id: DebateId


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
class Preparation(enum.Enum):
    """Whether teams know the motion of a round long before it."""

    PREPARED = "prepared"
    IMPROMPTU = "impromptu"


@final
class PreparationChoice(enum.Enum):
    """The preparation that a director chose for a round, or left to the format."""

    USUAL = "usual"
    PREPARED = "prepared"
    IMPROMPTU = "impromptu"


@final
class DebateStatus(enum.Enum):
    """What has become of a debate. One that has a result counts as held.

    A debate is forfeited if one of its teams withdrew from the tournament before it.
    It does not need its room or its judges.
    """

    TO_BE_HELD = "to_be_held"
    HELD = "held"
    FORFEITED = "forfeited"


@final
@dataclass(frozen=True, slots=True)
class DrawnInAdvance:
    """Every preliminary round is drawn at once, before the first is held."""


@final
@dataclass(frozen=True, slots=True)
class DrawnRoundByRound:
    """Each preliminary round is drawn on its own.

    The first `seeded_rounds` go by the teams' seeding groups, so the rounds before
    only have to be drawn. The others are power-paired, so those have to be finished.
    """

    seeded_rounds: Literal[0, 2]

    def is_seeded(self, rounds_before: int) -> bool:
        return rounds_before < self.seeded_rounds


type DrawSchedule = DrawnInAdvance | DrawnRoundByRound


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreliminaryRound[Debate]:
    """A preliminary round, which has no debates until it is drawn."""

    id: int
    preparation: Preparation
    debates: Mapping[DebateId, Debate]


def list_debates[Debate](
    rounds: Iterable[PreliminaryRound[Debate]],
) -> list[Debate]:
    return [debate for round_ in rounds for debate in round_.debates.values()]


@final
class TabbitDrawnInAdvanceError(TabbitError):
    pass


@final
class TabbitRoundFinishedError(TabbitError):
    pass


@final
class TabbitRoundUnfinishedError(TabbitError):
    pass


@final
class TabbitOtherDrawError(TabbitError):
    pass


@final
class TabbitDebateChangedError(TabbitError):
    """The debate is not at the revision that somebody saw before they changed it."""


@final
class TabbitEliminationRoundError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True)
class Progress:
    to_be_held: int
    held: int
    forfeited: int

    @property
    def is_drawn(self) -> bool:
        return self.to_be_held + self.held + self.forfeited > 0

    @property
    def is_finished(self) -> bool:
        return self.is_drawn and self.to_be_held == 0
