"""Drawing the preliminary rounds of a British Parliamentary tournament."""

import collections
from collections.abc import Callable
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence

from tabbit.debating.formats.british_parliamentary._debates import Position
from tabbit.debating.formats.british_parliamentary._debates import PreliminaryDebate
from tabbit.debating.formats.british_parliamentary._power_pairing.arrangements import (
    Arrangements,
)
from tabbit.debating.formats.british_parliamentary._power_pairing.history import History
from tabbit.debating.formats.british_parliamentary._power_pairing.pull_ups import (
    PullUpChoices,
)
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.turnout import Turnout

type TeamHistory = History[Position]


def team_histories(
    team_ids: Collection[int],
    rounds: Sequence[Collection[PreliminaryDebate]],
) -> dict[int, TeamHistory]:
    """Work out each team's history from the rounds before the one being drawn.

    The rounds are in the order that they were held.

    Raises:
        TabbitRoundUnfinishedError: If a round has no debates, or one of its
            debates has not been decided.
    """
    if any(len(debates) == 0 for debates in rounds):
        raise TabbitRoundUnfinishedError
    earlier = [*debates for debates in rounds]
    if any(debate.outcome is Undecided for debate in earlier):
        raise TabbitRoundUnfinishedError

    team_points = dict.fromkeys(team_ids, 0)
    pull_ups = dict.fromkeys(team_ids, 0)
    positions = {team_id: collections.Counter[Position]() for team_id in team_ids}
    for debate in earlier:
        for team_id in debate.positions.pulled_up(team_points):
            pull_ups[team_id] += 1
        for position, team_id in debate.positions.team_ids.items():
            positions[team_id][position] += 1
        for team_id, result in debate.team_results().items():
            team_points[team_id] += result.team_points

    return {
        team_id: History(
            team_points=team_points[team_id],
            pull_ups=pull_ups[team_id],
            positions=frozendict(positions[team_id]),
        )
        for team_id in team_ids
    }


def draw(
    histories: Mapping[int, TeamHistory],
    randbelow: Callable[[int], int],
) -> list[PreliminaryDebate]:
    """Draw a round by section 36 of the WUDC constitution.

    The rules are set out in `docs/reference/draws.md`. `randbelow` makes each
    choice. Given the number of ways to make it, `randbelow` returns a whole number
    below that, each with the same chance.

    The debates are listed by the lowest team ID in each, so that their order says
    nothing about which bracket a debate is in.

    Raises:
        TabbitTeamCountError: If there are no teams, or some debates would be short
            of teams.
    """
    Turnout(len(histories), len(Position)).check()

    choices = PullUpChoices.most_even(Position, histories)
    debates = []
    for bracket in choices.nth(randbelow(choices.count)):
        arrangements = Arrangements.of(Position, bracket.allowed)
        for team_ids in arrangements.nth(randbelow(arrangements.count)):
            positions = TeamPositions(Position, team_ids)
            debates.append(PreliminaryDebate(positions=positions))
    return sorted(debates, key=_lowest_team_id)


def _lowest_team_id(debate: PreliminaryDebate) -> int:
    return debate.positions.lowest_team_id
