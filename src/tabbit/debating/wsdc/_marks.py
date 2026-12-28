"""What judges give speeches, by the Judging Schedule of WSDC."""

from dataclasses import dataclass
from fractions import Fraction
from typing import ClassVar
from typing import final

from tabbit.debating.results import TabbitResultError
from tabbit.debating.wsdc._sides import Side
from tabbit.debating.wsdc._sides import Sides


@final
class TabbitMarksError(TabbitResultError):
    pass


@final
class TabbitSpeechTotalError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("The total for a speech is outside the marking range.")


@final
class TabbitTiedBallotError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("A judge cannot give both teams the same total.")


@final
@dataclass(frozen=True, slots=True)
class MarkRange:
    """The marks that a judge can give, which go up in halves."""

    lowest: int
    highest: int

    def allows(self, mark: Fraction) -> bool:
        is_whole_number_of_halves = (mark * 2).is_integer()
        return is_whole_number_of_halves and self.lowest <= mark <= self.highest

    def check(self, name: str, mark: Fraction) -> None:
        if not self.allows(mark):
            raise TabbitMarksError(
                f"{name} must be from {self.lowest} to {self.highest}, in whole or "
                "half marks.",
            )


@final
@dataclass(frozen=True, slots=True)
class SubstantiveMarks:
    """What a judge gave one of a team's three main speeches.

    `points_of_information` moves the total up or down if the points that the speaker
    offered were much better or worse than their speech. The total still has to be in
    the range that the rules allow (section 7.4 of the WSDC Manual of 2026, and rule
    1.3 of the Judging Schedule).
    """

    style_range: ClassVar = MarkRange(24, 32)
    content_range: ClassVar = MarkRange(24, 32)
    strategy_range: ClassVar = MarkRange(12, 16)
    points_of_information_range: ClassVar = MarkRange(-2, 2)
    total_range: ClassVar = MarkRange(60, 80)

    style: Fraction
    content: Fraction
    strategy: Fraction
    points_of_information: Fraction

    def __post_init__(self) -> None:
        self.style_range.check("Style", self.style)
        self.content_range.check("Content", self.content)
        self.strategy_range.check("Strategy", self.strategy)
        self.points_of_information_range.check(
            "Points of information",
            self.points_of_information,
        )
        if not self.total_range.allows(self.total):
            raise TabbitSpeechTotalError

    @property
    def total(self) -> Fraction:
        return self.style + self.content + self.strategy + self.points_of_information


@final
@dataclass(frozen=True, slots=True)
class ReplyMarks:
    """What a judge gave a team's reply, which is marked out of half as much."""

    style_range: ClassVar = MarkRange(12, 16)
    content_range: ClassVar = MarkRange(12, 16)
    strategy_range: ClassVar = MarkRange(6, 8)

    style: Fraction
    content: Fraction
    strategy: Fraction

    def __post_init__(self) -> None:
        self.style_range.check("Style in a reply", self.style)
        self.content_range.check("Content in a reply", self.content)
        self.strategy_range.check("Strategy in a reply", self.strategy)

    @property
    def total(self) -> Fraction:
        return self.style + self.content + self.strategy


@final
@dataclass(frozen=True, slots=True)
class TeamMarks:
    """What a judge gave a team's speeches, in speaking order."""

    substantive: tuple[SubstantiveMarks, SubstantiveMarks, SubstantiveMarks]
    reply: ReplyMarks

    @property
    def total(self) -> Fraction:
        return sum((marks.total for marks in self.substantive), self.reply.total)


@final
@dataclass(frozen=True, slots=True)
class JudgeBallot:
    marks: Sides[TeamMarks]

    def __post_init__(self) -> None:
        if self.marks.proposition.total == self.marks.opposition.total:
            raise TabbitTiedBallotError

    @property
    def vote(self) -> Side:
        if self.marks.proposition.total > self.marks.opposition.total:
            return Side.PROPOSITION
        else:
            return Side.OPPOSITION
