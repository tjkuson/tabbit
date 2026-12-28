import itertools
import random
from collections.abc import Mapping
from operator import attrgetter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.breaks import BestTeams
from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakStandings
from tabbit.debating.breaks import InstitutionCap
from tabbit.debating.breaks import RankedContender
from tabbit.debating.breaks import Speakers
from tabbit.debating.breaks import TabbitInstitutionCapError
from tabbit.debating.breaks import TagRule
from tabbit.debating.breaks import UndecidedTies
from tabbit.debating.teams import NoInstitution


def test_team_is_eligible_when_every_speaker_has_one_of_the_tags() -> None:
    """The speakers can have different tags, as in a break for ESL and EFL speakers."""
    rule = TagRule(speakers=Speakers.EVERY, tag_ids=frozenset({1, 2}))

    assert rule.is_met_by([{1}, {2, 3}])


@pytest.mark.parametrize(
    "speaker_tags",
    [
        pytest.param([{1}, {3}], id="one speaker has neither tag"),
        pytest.param([], id="no speakers"),
    ],
)
def test_team_is_not_eligible_unless_every_speaker_has_one_of_the_tags(
    speaker_tags: list[set[int]],
) -> None:
    """A team that nobody speaks for is not a team of ESL speakers."""
    rule = TagRule(speakers=Speakers.EVERY, tag_ids=frozenset({1, 2}))

    assert not rule.is_met_by(speaker_tags)


def test_team_with_a_novice_and_a_speaker_who_is_not_one_is_pro_am() -> None:
    """A category can be for teams where some but not every speaker has a tag."""
    rule = TagRule(speakers=Speakers.ONLY_SOME, tag_ids=frozenset({1}))

    assert rule.is_met_by([{1}, set()])


@pytest.mark.parametrize(
    "speaker_tags",
    [
        pytest.param([{1}, {1}], id="two novices"),
        pytest.param([set(), set()], id="no novices"),
    ],
)
def test_team_of_two_novices_or_of_none_is_not_pro_am(
    speaker_tags: list[set[int]],
) -> None:
    """Every speaker having the tag is as wrong as none of them having it."""
    rule = TagRule(speakers=Speakers.ONLY_SOME, tag_ids=frozenset({1}))

    assert not rule.is_met_by(speaker_tags)


def _contenders(
    *teams: tuple[int, int],
    institution_ids: Mapping[int, int] = frozendict(),
    points: int = 5,
) -> list[RankedContender]:
    """Give contenders by the ID and rank of each."""
    return [
        RankedContender(
            team_id=team_id,
            rank=rank,
            points=points,
            institution_id=institution_ids.get(team_id, NoInstitution),
        )
        for team_id, rank in teams
    ]


@pytest.mark.parametrize(
    ("order", "size", "breaking"),
    [
        pytest.param([2, 3], 3, [1, 2, 3], id="in order of ID"),
        pytest.param([3, 2], 3, [1, 3, 2], id="in the other order"),
        pytest.param([3, 2], 2, [1, 3], id="only one of them breaks"),
    ],
)
def test_tab_director_decides_between_teams_that_share_a_rank(
    order: list[int],
    size: int,
    breaking: list[int],
) -> None:
    """Either of two level teams can come first, or take the last place alone."""
    contenders = _contenders((1, 1), (2, 2), (3, 2), (4, 4))
    standings = BreakStandings(contenders=contenders, rule=BestTeams(), size=size)

    proposal = standings.propose([order])

    assert proposal == Break(team_ids=breaking, passed_over_ids=[], ties=[order])


def test_choice_only_counts_between_level_teams() -> None:
    """The tab director cannot put a team before a better one."""
    contenders = _contenders((1, 1), (2, 2), (3, 3))
    standings = BreakStandings(contenders=contenders, rule=BestTeams(), size=2)

    proposal = standings.propose([[3, 2, 1]])

    assert proposal == Break(team_ids=[1, 2], passed_over_ids=[], ties=[])


def test_tie_needs_a_choice_only_if_it_decides_who_breaks() -> None:
    """Teams 5 and 6 are level too, but neither of them breaks."""
    contenders = _contenders((1, 1), (2, 1), (3, 3), (4, 3), (5, 5), (6, 5))
    standings = BreakStandings(contenders=contenders, rule=BestTeams(), size=3)

    proposal = standings.propose([[1, 2]])

    assert proposal == UndecidedTies([[3, 4]])


@pytest.mark.parametrize(
    ("contenders", "follows"),
    [
        pytest.param(_contenders((1, 1), (2, 1), (3, 3)), True, id="same tie"),
        pytest.param(_contenders((2, 1), (1, 2), (3, 3)), True, id="tie gone"),
        pytest.param(_contenders((1, 1), (2, 2), (3, 3)), False, id="other order"),
        pytest.param(_contenders((1, 1), (2, 1), (3, 1)), False, id="new team"),
        pytest.param(_contenders((1, 1)), False, id="too few teams"),
        pytest.param(
            _contenders((1, 1), (2, 1), (3, 3), (4, 3)),
            True,
            id="new tie below the break",
        ),
    ],
)
def test_break_follows_the_standings_until_they_would_give_another(
    contenders: list[RankedContender],
    *,
    follows: bool,
) -> None:
    """The tab director put team 2 before team 1, which it was level with."""
    made = Break(team_ids=[2, 1], passed_over_ids=[], ties=[[2, 1]])
    standings = BreakStandings(contenders=contenders, rule=BestTeams(), size=2)

    assert standings.is_followed_by(made) == follows


def test_break_does_not_follow_the_standings_if_they_have_a_new_tie() -> None:
    """Team 1 was better than team 2, so nobody chose between them."""
    made = Break(team_ids=[1, 2], passed_over_ids=[], ties=[])
    contenders = _contenders((1, 1), (2, 1))
    standings = BreakStandings(contenders=contenders, rule=BestTeams(), size=2)

    assert not standings.is_followed_by(made)


@pytest.mark.parametrize(
    ("institution_ids", "points", "breaking"),
    [
        pytest.param({1: 9, 2: 9, 3: 9}, 5, [1, 2, 4, 5], id="next best team"),
        pytest.param(
            {1: 9, 2: 9, 3: 9, 5: 9},
            5,
            [1, 2, 4, 6],
            id="best team from elsewhere",
        ),
        pytest.param(
            {1: 9, 2: 9, 3: 9, 4: 9, 5: 8, 6: 8},
            5,
            [1, 2, 3, 5],
            id="one team from each institution",
        ),
        pytest.param({1: 9, 2: 9, 3: 9}, 4, [1, 2, 3, 4], id="nobody with the wins"),
    ],
)
def test_team_over_the_cap_gives_its_place_to_one_from_elsewhere(
    institution_ids: dict[int, int],
    points: int,
    breaking: list[int],
) -> None:
    """With two teams from an institution at most, team 3 breaks if too few others can."""
    contenders = _contenders(
        *[(team_id, team_id) for team_id in range(1, 7)],
        institution_ids=institution_ids,
        points=points,
    )

    cap = InstitutionCap(most_teams=2, wins_to_replace=5)
    chosen = cap.choose(contenders, size=4)

    assert [contender.team_id for contender in chosen] == breaking


@pytest.mark.parametrize(
    ("size", "most_teams"),
    [
        pytest.param(8, 3, id="quarter-finals"),
        pytest.param(16, 3, id="octo-finals"),
        pytest.param(24, 4, id="partial double octo-finals"),
        pytest.param(32, 5, id="double octo-finals"),
    ],
)
def test_cap_goes_up_with_the_size_of_the_break(size: int, most_teams: int) -> None:
    cap = InstitutionCap(most_teams=3, wins_to_replace=5)

    assert cap.for_size(size) == most_teams


@pytest.mark.parametrize(
    ("order", "breaking", "passed_over"),
    [
        pytest.param([2, 3, 4, 5], [1, 2, 3, 4], [], id="nobody over the cap"),
        pytest.param([2, 3, 5, 4], [1, 2, 3, 6], [5, 4], id="team 5 over the cap"),
    ],
)
def test_order_of_level_teams_can_decide_who_replaces_one_over_the_cap(
    order: list[int],
    breaking: list[int],
    passed_over: list[int],
) -> None:
    """Teams 2 to 5 are level. Team 4 cannot replace another, as team 1 breaks."""
    contenders = _contenders(
        (1, 1),
        *((team_id, 2) for team_id in (2, 3, 4, 5)),
        (6, 6),
        institution_ids={1: 9, 2: 8, 3: 8, 4: 9, 5: 8},
    )
    cap = InstitutionCap(most_teams=2, wins_to_replace=5)
    standings = BreakStandings(contenders=contenders, rule=cap, size=4)

    proposal = standings.propose([order])

    assert proposal == Break(
        team_ids=breaking,
        passed_over_ids=passed_over,
        ties=[order],
    )


@pytest.mark.parametrize("from_elsewhere", [4, 5, 6])
def test_tie_matters_if_only_one_of_its_teams_is_under_the_cap(
    from_elsewhere: int,
) -> None:
    """Teams 4 to 6 are level for the last two places, and team 7 comes after them.

    The other two are from an institution at its cap. If they come first, one of them
    breaks, as only team 7 can replace them. If not, neither does.
    """
    institution_ids = dict.fromkeys((1, 2, 4, 5, 6), 9) | {3: 8, from_elsewhere: 8}
    contenders = _contenders(
        (1, 1),
        (2, 2),
        (3, 3),
        (4, 4),
        (5, 4),
        (6, 4),
        (7, 7),
        institution_ids=institution_ids,
    )
    cap = InstitutionCap(most_teams=2, wins_to_replace=5)
    standings = BreakStandings(contenders=contenders, rule=cap, size=5)

    assert standings.propose([]) == UndecidedTies([[4, 5, 6]])


def test_institution_cap_lets_somebody_break() -> None:
    with pytest.raises(TabbitInstitutionCapError):
        InstitutionCap(most_teams=0, wins_to_replace=5)


def test_team_that_cannot_break_in_any_order_is_passed_over() -> None:
    """Teams 2 and 3 are level for the last place, but 2 is from team 1's institution."""
    contenders = _contenders((1, 1), (2, 2), (3, 2), institution_ids={1: 9, 2: 9})
    cap = InstitutionCap(most_teams=1, wins_to_replace=5)
    standings = BreakStandings(contenders=contenders, rule=cap, size=2)

    proposal = standings.propose([])

    assert proposal == Break(team_ids=[1, 3], passed_over_ids=[2], ties=[])


@st.composite
def _capped_standings(draw: st.DrawFn) -> BreakStandings:
    """Give some teams of a few institutions, many of them level, and an institution cap."""
    levels = draw(st.lists(st.integers(1, 3), min_size=2, max_size=5))
    ranks = [rank for level, teams in enumerate(levels) for rank in [level] * teams]
    institution = st.sampled_from([1, 2, 3, NoInstitution])
    return BreakStandings(
        contenders=[
            RankedContender(
                team_id=team_id,
                rank=rank,
                points=6 - rank,
                institution_id=draw(institution),
            )
            for team_id, rank in enumerate(ranks, start=1)
        ],
        rule=InstitutionCap(
            most_teams=draw(st.integers(1, 2)),
            wins_to_replace=draw(st.integers(3, 6)),
        ),
        size=draw(st.integers(1, len(ranks))),
    )


@given(_capped_standings())
def test_ties_are_undecided_exactly_when_their_order_changes_the_break(
    standings: BreakStandings,
) -> None:
    """The break is worked out for every order that the level teams could have."""
    by_rank = itertools.groupby(standings.contenders, key=attrgetter("rank"))
    orders = itertools.product(
        *(itertools.permutations(level) for _, level in by_rank),
    )
    breaks = {
        tuple(standings.rule.choose([*itertools.chain(*order)], standings.size))
        for order in orders
    }

    assert isinstance(standings.propose([]), UndecidedTies) == (len(breaks) > 1)


@given(_capped_standings(), st.randoms(use_true_random=False))
def test_break_is_proposed_again_from_the_ties_that_it_records(
    standings: BreakStandings,
    rng: random.Random,
) -> None:
    """The tab director has put every group of level teams in some order."""
    by_rank = itertools.groupby(standings.contenders, key=attrgetter("rank"))
    levels = [[contender.team_id for contender in level] for _, level in by_rank]
    proposal = standings.propose([rng.sample(level, len(level)) for level in levels])

    assert isinstance(proposal, Break)
    again = standings.propose(proposal.ties)
    assert isinstance(again, Break)
    assert again.team_ids == proposal.team_ids
    assert again.ties == proposal.ties
