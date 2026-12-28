import enum
from dataclasses import dataclass
from fractions import Fraction
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.wsdc._results import SettledTeamResult
from tabbit.debating.wsdc._tournament_size import is_small_tournament


@final
class BallotCount(enum.Enum):
    """How the ballots that a team has won add up, to separate teams on equal wins."""

    EVERY_BALLOT = "every_ballot"
    OUT_OF_THREE = "out_of_three"

    def count(self, result: SettledTeamResult) -> Fraction:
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

    draw_method: DrawMethod
    ballot_count: BallotCount

    @classmethod
    def usual(cls) -> Self:
        return cls(
            draw_method=DrawMethod.BY_TEAM_COUNT,
            ballot_count=BallotCount.EVERY_BALLOT,
        )
