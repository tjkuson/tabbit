"""How an Australs debate ends."""

import collections
import enum
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from statistics import mean
from typing import assert_never
from typing import final

from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.ballots import TabbitNoCastingVoteError
from tabbit.debating.ballots import Tally
from tabbit.debating.formats.australs._marks import MarkingScale
from tabbit.debating.formats.australs._marks import TeamMarks
from tabbit.debating.formats.australs._sides import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.marks import MarkRange
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.roster import NoChair
from tabbit.debating.roster import Roster
from tabbit.debating.rulings import RuledTeamResult
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import Speech
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.speeches import best_of_each


@final
class TabbitReplySpeakerError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__(
            "The first or second speaker gives the reply, unless they also gave the "
            "third speech.",
        )


@final
class TabbitTooManySpeechesError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("Nobody can give more than two speeches in a debate.")


@final
class TabbitIronPersonPermissionError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__(
            "Say whether a team had permission to be iron-person if one speaker gave "
            "two of its main speeches, and only then.",
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class RefusedMark:
    """A mark that the tournament's scale does not allow, and what it does allow."""

    judge_id: JudgeId
    side: Side
    speech: Speech
    mark: Fraction
    allowed: MarkRange


@final
class TabbitMarksNotAllowedError(TabbitResultError):
    def __init__(self, refused: Sequence[RefusedMark]) -> None:
        super().__init__("Some marks are not on the tournament's scale.")
        self.refused = refused


@final
class IronPersonPermission(enum.Enum):
    """Whether the Adjudication Core or the Equity Team let a team be iron-person."""

    GIVEN = "given"
    NOT_GIVEN = "not_given"


NotIronPerson = sentinel("NotIronPerson")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class TeamSpeakers:
    """Who gave each of a team's speeches, in speaking order.

    A team is iron-person if one of its speakers was missing, and another gave two of
    the main speeches.
    """

    substantive: tuple[int, int, int]
    reply: int
    iron_person: IronPersonPermission | NotIronPerson = NotIronPerson

    def __post_init__(self) -> None:
        *first_two, third = self.substantive
        if self.reply == third or self.reply not in first_two:
            raise TabbitReplySpeakerError
        speeches = collections.Counter([*self.substantive, self.reply])
        if max(speeches.values()) > 2:
            raise TabbitTooManySpeechesError
        has_repeat = len(set(self.substantive)) < len(self.substantive)
        if has_repeat != self.is_iron_person:
            raise TabbitIronPersonPermissionError

    @property
    def is_iron_person(self) -> bool:
        return self.iron_person is not NotIronPerson

    def by_speech(self) -> Mapping[Speech, int]:
        return dict(zip(Speech, [*self.substantive, self.reply], strict=True))


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class JudgedTeamResult:
    """How a team did in a debate that was held.

    The chair settles level votes, so those do not say who won.
    """

    has_won: bool
    votes: int
    score: Fraction


type TeamResult = JudgedTeamResult | RuledTeamResult


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class BallotSet:
    """What a panel handed in. The chair settles the debate if the votes are level."""

    speakers: ByPosition[Side, TeamSpeakers]
    ballots: PanelBallots[Side, TeamMarks]

    def check_people(self, positions: TeamPositions[Side], roster: Roster) -> None:
        for side, speakers in self.speakers.values.items():
            roster.check_speakers(
                positions.team_ids[side],
                [*speakers.substantive, speakers.reply],
            )
        roster.check_ballots(self.ballots.by_judge.keys())

    def check_marks(self, marking: MarkingScale) -> None:
        """Check every mark.

        Raises:
            TabbitMarksNotAllowedError: If any are not on the scale.
        """
        refused = [
            RefusedMark(
                judge_id=judge_id,
                side=side,
                speech=speech,
                mark=mark,
                allowed=marking.range_for(speech.kind),
            )
            for judge_id, ballot in self.ballots.by_judge.items()
            for side, marks in ballot.marks.values.items()
            for speech, mark in marks.by_speech().items()
            if not marking.range_for(speech.kind).allows(mark)
        ]
        if len(refused) > 0:
            raise TabbitMarksNotAllowedError(refused)

    def settle(self, roster: Roster) -> PanelDecision:
        """Work out what the panel decided.

        Raises:
            TabbitNoCastingVoteError: If the votes are level, and nobody is in the
                chair.
        """
        chair = roster.find_chair()
        if not self.ballots.are_votes_level:
            casting_vote = NoCastingVote
        elif chair is NoChair:
            raise TabbitNoCastingVoteError
        else:
            casting_vote = chair
        return PanelDecision(ballot_set=self, casting_vote=casting_vote)


@final
@dataclass(frozen=True, slots=True)
class PanelDecision:
    """What a panel decided. Only the marks of judges who agreed with it count.

    The chair has a casting vote only if the votes were level.
    """

    ballot_set: BallotSet
    casting_vote: JudgeId | NoCastingVote = NoCastingVote

    def __post_init__(self) -> None:
        self._tally()

    def team_results(self) -> dict[Side, JudgedTeamResult]:
        tally = self._tally()
        return {
            side: JudgedTeamResult(
                has_won=side == tally.winner,
                votes=tally.votes[side],
                score=mean(marks.total for marks in self._marks_that_count(side)),
            )
            for side in Side
        }

    def speaker_marks(self, kind: SpeechKind) -> dict[int, Fraction]:
        """Give each speaker the average for their speech, or for the better of two."""
        speeches = []
        for side, speakers in self.ballot_set.speakers.values.items():
            marks = self._marks_that_count(side)
            match kind:
                case SpeechKind.SUBSTANTIVE:
                    averages = [
                        mean(of_speech)
                        for of_speech in zip(
                            *(of_team.substantive for of_team in marks),
                            strict=True,
                        )
                    ]
                    speeches += zip(speakers.substantive, averages, strict=True)
                case SpeechKind.REPLY:
                    average = mean(of_team.reply for of_team in marks)
                    speeches.append((speakers.reply, average))
                case _:  # pragma: no cover
                    assert_never(kind)
        return best_of_each(speeches)

    def _tally(self) -> Tally[Side]:
        return self.ballot_set.ballots.tally(self.casting_vote)

    def _marks_that_count(self, side: Side) -> Sequence[TeamMarks]:
        winner = self._tally().winner
        return [
            ballot.marks.of(side)
            for ballot in self.ballot_set.ballots.by_judge.values()
            if ballot.vote == winner
        ]


type Result = BallotSet | Ruling
