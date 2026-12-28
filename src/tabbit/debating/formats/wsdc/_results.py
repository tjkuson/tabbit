"""How a debate ends, by the Tournament Committee and Debate Rules of August 2026."""

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from fractions import Fraction
from statistics import mean
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.ballots import Tally
from tabbit.debating.formats.wsdc._marks import TeamMarks
from tabbit.debating.formats.wsdc._sides import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.panel_sizes import PanelSizes
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.roster import Roster
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rulings import RuledTeamResult
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import SpeechKind


@final
class TabbitRepeatedSpeakerError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("A team announces three different speakers.")


@final
class TabbitSpeakerNotAnnouncedError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("Only the speakers whom a team announced can speak for it.")


@final
@dataclass(frozen=True, slots=True)
class JudgedTeamResult:
    """How a team did in a debate that was held.

    The votes are what the judges gave, and the ballots also have those that
    rule 11.9(c) awards for judges who were missing.
    """

    ballots_for: int
    ballots_against: int
    votes_for: int
    votes_against: int
    score: Fraction

    @property
    def has_won(self) -> bool:
        return self.ballots_for > self.ballots_against


@final
@dataclass(frozen=True, slots=True)
class WalkoverTeamResult:
    ballots_for: int
    ballots_against: int

    @classmethod
    def won(cls) -> Self:
        return cls(ballots_for=3, ballots_against=0)

    @classmethod
    def lost(cls) -> Self:
        return cls(ballots_for=0, ballots_against=3)

    @property
    def has_won(self) -> bool:
        return self.ballots_for > self.ballots_against


@final
@dataclass(frozen=True, slots=True)
class UnopposedTeamResult:
    """How a team did against one that withdrew after every round was drawn.

    Its other debates decide this, so it has no ballots until the standings.
    """


type SettledTeamResult = JudgedTeamResult | WalkoverTeamResult | RuledTeamResult

type TeamResult = SettledTeamResult | UnopposedTeamResult


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class TeamSpeakers:
    """Whom a team announced for its three places, and who gave each speech.

    A main speech in another speaker's place is a substitute speech, and so is a reply
    by the third speaker (rules 5.2 and 5.3). It counts for the team, but not for its
    speaker.
    """

    announced: tuple[int, int, int]
    substantive: tuple[int, int, int]
    reply: int

    def __post_init__(self) -> None:
        if len(set(self.announced)) < len(self.announced):
            raise TabbitRepeatedSpeakerError
        if not {*self.substantive, self.reply}.issubset(self.announced):
            raise TabbitSpeakerNotAnnouncedError

    def own_places(self) -> dict[int, int]:
        """Give the place, from 0, of each speaker who gave their own main speech."""
        return {
            speaker_id: place
            for place, speaker_id in enumerate(self.announced)
            if self.substantive[place] == speaker_id
        }

    @property
    def is_reply_substitute(self) -> bool:
        *_, third = self.announced
        return self.reply == third

    @property
    def substitute_speeches(self) -> int:
        main_speeches = len(self.substantive) - len(self.own_places())
        return main_speeches + self.is_reply_substitute


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PanelDecision:
    """What a panel decided, from the ballot of each judge who saw the debate through.

    `absent` has the judges who should have given a ballot and did not. That can leave
    the ballots evenly split. The casting vote then goes to the senior judge, whom the
    chief adjudicator names (rule 11.9(c)).
    """

    speakers: ByPosition[Side, TeamSpeakers]
    ballots: PanelBallots[Side, TeamMarks]
    casting_vote: JudgeId | NoCastingVote = NoCastingVote
    absent: frozenset[JudgeId] = frozenset()

    def __post_init__(self) -> None:
        self._tally()
        if not self.absent.isdisjoint(self.ballots.by_judge):
            raise TabbitResultError("A judge who gave a ballot was not absent.")

    def check_people(
        self,
        positions: TeamPositions[Side],
        roster: Roster,
        absent_before: AbstractSet[JudgeId],
    ) -> None:
        for side, speakers in self.speakers.values.items():
            roster.check_speakers(positions.team_ids[side], speakers.announced)
        roster.check_ballots(
            self.ballots.by_judge.keys(),
            absent=self.absent,
            absent_before=absent_before,
        )

    @property
    def panel_size(self) -> int:
        """Say how many judges should have been on the panel.

        That is an odd number, and at least three (rule 11.2). If the judges do not add
        up to one, another was missing.
        """
        judge_count = len(self.ballots.by_judge) + len(self.absent)
        return PanelSizes.ODD.with_room_for(judge_count, smallest=3)

    def score(self, side: Side) -> Fraction:
        """Average what the judges gave a team's speeches in all."""
        return mean(marks.total for marks in self.ballots.marks_for(side))

    def speaker_marks(self, kind: SpeechKind) -> dict[int, Fraction]:
        """Average what the judges gave each speech that counts, by speaker."""
        scores = {}
        for side, speakers in self.speakers.values.items():
            marks = self.ballots.marks_for(side)
            match kind:
                case SpeechKind.SUBSTANTIVE:
                    for speaker_id, place in speakers.own_places().items():
                        totals = [of_team.substantive[place].total for of_team in marks]
                        scores[speaker_id] = mean(totals)
                case SpeechKind.REPLY:
                    if not speakers.is_reply_substitute:
                        totals = [of_team.reply.total for of_team in marks]
                        scores[speakers.reply] = mean(totals)
                case _:  # pragma: no cover
                    assert_never(kind)
        return scores

    def team_results(
        self, positions: TeamPositions[Side]
    ) -> Mapping[int, JudgedTeamResult]:
        tally = self._tally()
        awarded = self._award_ballots(tally)
        return positions.by_team(
            {
                side: JudgedTeamResult(
                    ballots_for=awarded[side],
                    ballots_against=awarded[side.other],
                    votes_for=tally.votes[side],
                    votes_against=tally.votes[side.other],
                    score=self.score(side),
                )
                for side in Side
            },
        )

    def _tally(self) -> Tally[Side]:
        return self.ballots.tally(self.casting_vote)

    def _award_ballots(self, tally: Tally[Side]) -> dict[Side, int]:
        """Add to the votes those that the missing judges would have given.

        Rule 11.9(c) decides who gets them, along with "Missing judges" in
        `docs/reference/wsdc.md`.
        """
        winner = tally.winner
        loser = winner.other
        has_every_vote = tally.votes[loser] == 0
        most_of_panel = self.panel_size // 2 + 1
        if has_every_vote or tally.votes[winner] >= most_of_panel:
            against_winner = tally.votes[loser]
        else:
            against_winner = self.panel_size - most_of_panel
        return {winner: self.panel_size - against_winner, loser: against_winner}


@final
@dataclass(frozen=True, slots=True)
class Walkover:
    """A debate that was not held, because a team did not take part.

    By section 4.5 of the Procedures for Power-Pairing, a team that is absent loses
    3-0 and one that is present wins 3-0. Neither is given a score. `absent` has the
    IDs of the teams that did not take part.
    """

    absent: frozenset[int]

    def __post_init__(self) -> None:
        if len(self.absent) == 0:
            raise TabbitResultError("A team must be absent from a walkover.")

    def team_results(
        self,
        positions: TeamPositions[Side] | TeamPositions[BracketPlace],
    ) -> Mapping[int, WalkoverTeamResult]:
        return {
            team_id: WalkoverTeamResult.lost()
            if team_id in self.absent
            else WalkoverTeamResult.won()
            for team_id in positions.team_ids.values()
        }


@final
@dataclass(frozen=True, slots=True)
class Forfeit:
    """A debate that is not held, because a team has withdrawn from the tournament.

    Nobody enters this as a result. It follows from the team's withdrawal. If the
    draw is round by round, it is a walkover like any other (rule 6.4(e)).
    """

    withdrawn: frozenset[int]
    schedule: DrawSchedule

    def __post_init__(self) -> None:
        if len(self.withdrawn) == 0:
            raise TabbitResultError("A team must have withdrawn from a forfeit.")

    def team_results(self, positions: TeamPositions[Side]) -> Mapping[int, TeamResult]:
        return {
            team_id: WalkoverTeamResult.lost()
            if team_id in self.withdrawn
            else self._result_of_opponent()
            for team_id in positions.team_ids.values()
        }

    def _result_of_opponent(self) -> TeamResult:
        match self.schedule:
            case DrawnInAdvance():
                return UnopposedTeamResult()
            case DrawnRoundByRound():
                return WalkoverTeamResult.won()
            case _:  # pragma: no cover
                assert_never(self.schedule)


type Result = PanelDecision | Walkover | Ruling
