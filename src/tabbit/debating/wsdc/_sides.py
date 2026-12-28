import enum
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self
from typing import assert_never
from typing import final


@final
class Side(enum.Enum):
    PROPOSITION = "proposition"
    OPPOSITION = "opposition"

    @property
    def other(self) -> Side:
        match self:
            case Side.PROPOSITION:
                return Side.OPPOSITION
            case Side.OPPOSITION:
                return Side.PROPOSITION
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True)
class Sides[T]:
    """Whatever each side of a debate has one of, such as its marks."""

    proposition: T
    opposition: T

    def of(self, side: Side) -> T:
        match side:
            case Side.PROPOSITION:
                return self.proposition
            case Side.OPPOSITION:
                return self.opposition
            case _:  # pragma: no cover
                assert_never(side)

    def by_side(self) -> dict[Side, T]:
        return {side: self.of(side) for side in Side}

    @classmethod
    def from_mapping(cls, by_side: Mapping[Side, T]) -> Self:
        return cls(
            proposition=by_side[Side.PROPOSITION],
            opposition=by_side[Side.OPPOSITION],
        )
