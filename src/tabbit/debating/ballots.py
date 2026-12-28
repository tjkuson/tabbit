"""Debates that are decided by votes, where each judge gives a ballot of their own."""

import collections
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Protocol
from typing import Self
from typing import final

from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import OpposedSide
from tabbit.debating.results import TabbitResultError


@final
class TabbitTiedBallotError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("A judge cannot give both teams the same total.")


@final
class TabbitVoteNotInMarksError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("The team that a judge votes for has the higher total.")


@final
class TabbitNoCastingVoteError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("The votes are level, and no judge has a casting vote.")


NoCastingVote = sentinel("NoCastingVote")


class TeamMarks(Protocol):
    """What a judge gave a team's speeches."""

    @property
    def total(self) -> Fraction: ...


@final
@dataclass(frozen=True, slots=True)
class JudgeBallot[Side: OpposedSide, Marks: TeamMarks]:
    """What a judge gave each side. The side with the higher total has their vote."""

    marks: ByPosition[Side, Marks]

    def __post_init__(self) -> None:
        totals = {marks.total for marks in self.marks.values.values()}
        if len(totals) < len(self.marks.values):
            raise TabbitTiedBallotError

    @classmethod
    def handed_in(cls, vote: Side, marks: ByPosition[Side, Marks]) -> Self:
        """Read a paper ballot, which names the winner as well as giving marks.

        If they disagree, the judge or whoever typed the ballot has made a mistake.

        Raises:
            TabbitTiedBallotError: If both sides have the same total.
            TabbitVoteNotInMarksError: If the other side has the higher total.
        """
        ballot = cls(marks)
        if ballot.vote != vote:
            raise TabbitVoteNotInMarksError
        return ballot

    @property
    def vote(self) -> Side:
        def total(side: Side) -> Fraction:
            return self.marks.of(side).total

        return max(self.marks.values, key=total)


@final
@dataclass(frozen=True, slots=True)
class Tally[Side: OpposedSide]:
    """How many votes each side had, and which of them won."""

    winner: Side
    votes: frozendict[Side, int]


@final
@dataclass(frozen=True, slots=True)
class PanelBallots[Side: OpposedSide, Marks: TeamMarks]:
    """The ballots of a panel, whose votes decide a debate."""

    by_judge: frozendict[JudgeId, JudgeBallot[Side, Marks]]

    def __post_init__(self) -> None:
        if len(self.by_judge) == 0:
            raise TabbitResultError("At least one judge has to give a ballot.")

    @property
    def are_votes_level(self) -> bool:
        first, second = self._count_votes().values()
        return first == second

    def tally(self, casting_vote: JudgeId | NoCastingVote) -> Tally[Side]:
        """Count the votes. If they are level, the judge with the casting vote decides.

        Raises:
            TabbitNoCastingVoteError: If they are level, and nobody has one.
        """
        if casting_vote is not NoCastingVote and casting_vote not in self.by_judge:
            raise TabbitResultError(
                "The judge with the casting vote must have given a ballot.",
            )
        votes = self._count_votes()
        if not self.are_votes_level:
            winner = max(votes, key=votes.__getitem__)
        elif casting_vote is NoCastingVote:
            raise TabbitNoCastingVoteError
        else:
            winner = self.by_judge[casting_vote].vote
        return Tally(winner, votes)

    def marks_for(self, side: Side) -> Sequence[Marks]:
        """List what each judge gave a side."""
        return [ballot.marks.of(side) for ballot in self.by_judge.values()]

    def _count_votes(self) -> frozendict[Side, int]:
        cast = collections.Counter(ballot.vote for ballot in self.by_judge.values())
        [side, *_] = cast
        return frozendict({side: cast[side], side.other: cast[side.other]})
