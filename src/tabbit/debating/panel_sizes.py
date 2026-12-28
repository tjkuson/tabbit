"""How many judges with a vote should be on a debate."""

import enum
from typing import assert_never
from typing import final

from tabbit.exceptions import TabbitError


@final
class TabbitEvenPanelError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__("The panel has to have an odd number of judges.")


@final
class PanelSizes(enum.Enum):
    """The sizes that a format's panels can have."""

    ANY = "any"
    ODD = "odd"

    @property
    def step(self) -> int:
        match self:
            case PanelSizes.ANY:
                return 1
            case PanelSizes.ODD:
                return 2
            case _:  # pragma: no cover
                assert_never(self)

    def allows(self, size: int) -> bool:
        return (size - 1) % self.step == 0

    def check(self, size: int) -> None:
        """Check that a panel can have this size.

        Raises:
            TabbitEvenPanelError: If it is even, and panels have to be odd.
        """
        if not self.allows(size):
            raise TabbitEvenPanelError

    def with_room_for(self, judge_count: int, *, smallest: int) -> int:
        """Give the size of the smallest panel that has places for these judges."""
        size = max(judge_count, smallest)
        return size if self.allows(size) else size + 1
