import enum
from dataclasses import dataclass
from dataclasses import field
from fractions import Fraction
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.breaks import BreakRule
from tabbit.debating.breaks import InstitutionCap
from tabbit.debating.formats.australs._marks import MarkingScale
from tabbit.debating.regulations import Stage
from tabbit.debating.regulations import TabbitBreakRuleInUseError
from tabbit.debating.regulations import TabbitGivenMarksNotAllowedError
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.standings import TeamMeasure


@final
class TeamRanking(enum.Enum):
    """What ranks teams before their speaker points do, and puts them in brackets.

    The constitution has the win-loss ratio, but tournaments go by wins. The order is
    the same if as many debates count for every team.
    """

    WINS = "wins"
    WIN_RATIO = "win_ratio"

    @property
    def measure(self) -> TeamMeasure:
        match self:
            case TeamRanking.WINS:
                return TeamMeasure.WINS
            case TeamRanking.WIN_RATIO:
                return TeamMeasure.WIN_RATIO
            case _:  # pragma: no cover
                assert_never(self)

    def score(self, wins: int, debate_count: int) -> Fraction:
        match self:
            case TeamRanking.WINS:
                return Fraction(wins)
            case TeamRanking.WIN_RATIO:
                return Fraction(wins, max(1, debate_count))
            case _:  # pragma: no cover
                assert_never(self)


@final
class PullUp(enum.Enum):
    """Which team goes up to a bracket with an odd number of teams.

    The constitution has both rules. By section 55.6, it is the best team of the bracket
    below. By section 55.9, it is one of the best quarter of that bracket, or of its
    best two teams if they are more. Of those, the team that has been pulled up least
    often goes, and then the one with the most speaker points.
    """

    BEST_TEAM = "best_team"
    LEAST_PULLED_UP = "least_pulled_up"


def usual_institution_cap() -> InstitutionCap:
    """Give the cap of sections 30 and 31."""
    return InstitutionCap(most_teams=3, wins_to_replace=5)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Regulations:
    """What an Australs tournament can do differently from the constitution.

    A team that is iron-person in more rounds than the most cannot break. A speaker who
    misses more than the most is listed without a rank.
    """

    marking: MarkingScale = field(default_factory=MarkingScale.usual)
    team_ranking: TeamRanking = TeamRanking.WINS
    pull_up: PullUp = PullUp.BEST_TEAM
    break_rule: BreakRule = field(default_factory=usual_institution_cap)
    most_iron_person_rounds: int = 3
    most_missed_rounds: int = 3

    def draw_schedule(self, _team_count: int) -> DrawnRoundByRound:
        return DrawnRoundByRound(seeded_rounds=0)

    def check_change(self, new: Self, stage: Stage) -> None:
        """Check that a tournament could go on by other regulations.

        Raises:
            TabbitGivenMarksNotAllowedError: If judges have given marks that would not
                be on the scale.
            TabbitBreakRuleInUseError: If an elimination round is drawn, from teams
                that broke by the current rules.
        """
        if not new.marking.allows_all(stage.marks_given):
            raise TabbitGivenMarksNotAllowedError
        has_same_break_rules = (
            new.team_ranking == self.team_ranking
            and new.break_rule == self.break_rule
            and new.most_iron_person_rounds == self.most_iron_person_rounds
        )
        if stage.has_elimination_draw and not has_same_break_rules:
            raise TabbitBreakRuleInUseError
