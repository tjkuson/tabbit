import enum
from collections.abc import Iterable
from fractions import Fraction
from typing import final


@final
class SpeechKind(enum.Enum):
    """A reply sums a debate up for a team, and has marks and standings of its own."""

    SUBSTANTIVE = "substantive"
    REPLY = "reply"


@final
class Speech(enum.Enum):
    """The speeches of a team, in speaking order."""

    FIRST = "first"
    SECOND = "second"
    THIRD = "third"
    REPLY = "reply"

    @property
    def kind(self) -> SpeechKind:
        if self is Speech.REPLY:
            return SpeechKind.REPLY
        else:
            return SpeechKind.SUBSTANTIVE

    @property
    def label(self) -> str:
        return self.value if self is Speech.REPLY else f"{self.value} speech"


def best_of_each(marks: Iterable[tuple[int, Fraction]]) -> dict[int, Fraction]:
    """Give each speaker the best of their marks, from the ID and mark of each speech.

    A speaker who stands in for another on their team gives two speeches in a debate.
    """
    best: dict[int, Fraction] = {}
    for speaker_id, mark in marks:
        best[speaker_id] = max(mark, best.get(speaker_id, mark))
    return best
