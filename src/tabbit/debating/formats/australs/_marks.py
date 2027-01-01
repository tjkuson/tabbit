from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import ClassVar
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.marks import MarkRange
from tabbit.debating.marks import MarkStep
from tabbit.debating.speeches import Speech
from tabbit.debating.speeches import SpeechKind
from tabbit.exceptions import TabbitError


@final
class TabbitMarkLimitError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__("A mark cannot be that low or that high.")


@final
class TabbitTotalsCannotDifferError(TabbitError, ValueError):
    def __init__(self) -> None:
        super().__init__("Judges would have to give every team the same marks.")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class TeamMarks:
    """What a judge gave a team's speeches, in speaking order."""

    substantive: tuple[Fraction, Fraction, Fraction]
    reply: Fraction

    @property
    def total(self) -> Fraction:
        return sum(self.substantive, self.reply)

    def by_speech(self) -> Mapping[Speech, Fraction]:
        return dict(zip(Speech, [*self.substantive, self.reply], strict=True))


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class MarkingScale:
    """The marks that a tournament's judges can give.

    A judge votes for the team with more marks, so the scale has to let two teams get
    different totals.
    """

    limits: ClassVar = MarkRange(0, 1000, MarkStep.HALF_MARKS)

    substantive: MarkRange
    reply: MarkRange

    def __post_init__(self) -> None:
        ranges = [self.substantive, self.reply]
        if any(
            range_.lowest < self.limits.lowest or range_.highest > self.limits.highest
            for range_ in ranges
        ):
            raise TabbitMarkLimitError
        if all(range_.lowest == range_.highest for range_ in ranges):
            raise TabbitTotalsCannotDifferError

    @classmethod
    def usual(cls) -> Self:
        """Give the ranges of the Australs judging manual."""
        return cls(
            substantive=MarkRange(70, 80, MarkStep.WHOLE_MARKS),
            reply=MarkRange(35, 40, MarkStep.HALF_MARKS),
        )

    def range_for(self, kind: SpeechKind) -> MarkRange:
        match kind:
            case SpeechKind.SUBSTANTIVE:
                return self.substantive
            case SpeechKind.REPLY:
                return self.reply
            case _:  # pragma: no cover
                assert_never(kind)

    def allows_all(self, marks: Mapping[SpeechKind, Collection[Fraction]]) -> bool:
        return all(
            self.range_for(kind).allows(mark)
            for kind, of_kind in marks.items()
            for mark in of_kind
        )
