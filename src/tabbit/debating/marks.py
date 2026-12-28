"""The marks that judges can give."""

import enum
from dataclasses import dataclass
from fractions import Fraction
from typing import assert_never
from typing import final
from typing import override

from tabbit.debating.results import TabbitResultError
from tabbit.exceptions import TabbitError


@final
class TabbitMarkRangeError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__("The lowest mark cannot be above the highest.")


@final
class TabbitMarksError(TabbitResultError):
    def __init__(self, name: str, allowed: MarkRange) -> None:
        super().__init__(f"{name} must be {allowed}.")


@final
class MarkStep(enum.Enum):
    WHOLE_MARKS = "whole_marks"
    HALF_MARKS = "half_marks"

    @override
    def __str__(self) -> str:
        match self:
            case MarkStep.WHOLE_MARKS:
                return "whole marks"
            case MarkStep.HALF_MARKS:
                return "whole or half marks"
            case _:  # pragma: no cover
                assert_never(self)

    @property
    def size(self) -> Fraction:
        match self:
            case MarkStep.WHOLE_MARKS:
                return Fraction(1)
            case MarkStep.HALF_MARKS:
                return Fraction(1, 2)
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True)
class MarkRange:
    lowest: int
    highest: int
    step: MarkStep

    def __post_init__(self) -> None:
        if self.lowest > self.highest:
            raise TabbitMarkRangeError

    @override
    def __str__(self) -> str:
        return f"from {self.lowest} to {self.highest}, in {self.step}"

    def allows(self, mark: Fraction) -> bool:
        is_on_step = (mark / self.step.size).is_integer()
        return is_on_step and self.lowest <= mark <= self.highest

    def check(self, name: str, mark: Fraction) -> None:
        if not self.allows(mark):
            raise TabbitMarksError(name, self)
