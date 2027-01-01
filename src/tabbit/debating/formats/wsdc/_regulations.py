import enum
from dataclasses import dataclass
from fractions import Fraction
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.breaks import BestTeams
from tabbit.debating.formats.wsdc._results import JudgedTeamResult
from tabbit.debating.formats.wsdc._results import WalkoverTeamResult
from tabbit.debating.formats.wsdc._tournament_size import is_small_tournament
from tabbit.debating.regulations import Stage
from tabbit.debating.regulations import TabbitBallotCountInUseError
from tabbit.debating.regulations import TabbitDrawMethodInUseError
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule


@final
class BallotCount(enum.Enum):
    """How the ballots that a team has won add up, to separate teams on equal wins."""

    EVERY_BALLOT = "every_ballot"
    OUT_OF_THREE = "out_of_three"

    def count(self, result: JudgedTeamResult | WalkoverTeamResult) -> Fraction:
        match self:
            case BallotCount.EVERY_BALLOT:
                return Fraction(result.ballots_for)
            case BallotCount.OUT_OF_THREE:
                ballots = result.ballots_for + result.ballots_against
                return Fraction(3 * result.ballots_for, ballots)
            case _:  # pragma: no cover
                assert_never(self)


@final
class DrawMethod(enum.Enum):
    BY_TEAM_COUNT = "by_team_count"
    IN_ADVANCE = "in_advance"
    ROUND_BY_ROUND = "round_by_round"

    def schedule(self, team_count: int) -> DrawSchedule:
        """Say how a tournament that started with this many teams draws its rounds.

        If they are drawn round by round, the first two are seeded (rule 6.3).
        """
        match self:
            case DrawMethod.IN_ADVANCE:
                return DrawnInAdvance()
            case DrawMethod.BY_TEAM_COUNT if is_small_tournament(team_count):
                return DrawnInAdvance()
            case DrawMethod.BY_TEAM_COUNT | DrawMethod.ROUND_BY_ROUND:
                return DrawnRoundByRound(seeded_rounds=2)
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Regulations:
    """What a WSDC tournament can do differently from the rules.

    By the rules, how many teams there are decides how they are drawn (rules 6.1 to
    6.3). The rules count the adjudications in a team's favour (rule 7.1), so a debate
    with a larger panel is worth more. Counting each debate out of three avoids that.
    """

    draw_method: DrawMethod = DrawMethod.BY_TEAM_COUNT
    ballot_count: BallotCount = BallotCount.EVERY_BALLOT

    @property
    def break_rule(self) -> BestTeams:
        return BestTeams()

    def draw_schedule(self, team_count: int) -> DrawSchedule:
        """Say how the rounds are drawn if this many teams start the tournament."""
        return self.draw_method.schedule(team_count)

    def check_change(self, new: Self, stage: Stage) -> None:
        """Check that a tournament could go on by other regulations.

        Raises:
            TabbitDrawMethodInUseError: If some rounds are drawn, and the others would
                be drawn in another way.
            TabbitBallotCountInUseError: If an elimination round is drawn, from teams
                that were ranked by how ballots are counted now.
        """
        schedule = self.draw_schedule(stage.team_count)
        is_other_schedule = new.draw_schedule(stage.team_count) != schedule
        if stage.has_preliminary_draw and is_other_schedule:
            raise TabbitDrawMethodInUseError
        if stage.has_elimination_draw and new.ballot_count != self.ballot_count:
            raise TabbitBallotCountInUseError
