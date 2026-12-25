import pytest

from tabbit.debating.breaks import Break
from tabbit.debating.breaks import Speakers
from tabbit.debating.breaks import TagRule
from tabbit.debating.breaks import is_eligible


def test_team_is_eligible_when_every_speaker_has_one_of_the_tags() -> None:
    """The speakers can have different tags, as in a break for ESL and EFL speakers."""
    rule = TagRule(speakers=Speakers.EVERY, tag_ids=frozenset({1, 2}))

    assert is_eligible(rule, [{1}, {2, 3}])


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

    assert not is_eligible(rule, speaker_tags)


def test_team_with_a_novice_and_a_speaker_who_is_not_one_is_pro_am() -> None:
    """A category can be for teams where some but not every speaker has a tag."""
    rule = TagRule(speakers=Speakers.ONLY_SOME, tag_ids=frozenset({1}))

    assert is_eligible(rule, [{1}, set()])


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

    assert not is_eligible(rule, speaker_tags)


@pytest.mark.parametrize(
    ("team_ids", "size"),
    [
        pytest.param([1, 2, 3], 3, id="in order of ID"),
        pytest.param([1, 3, 2], 3, id="in the other order"),
        pytest.param([1, 3], 2, id="only one of them breaks"),
    ],
)
def test_tab_director_decides_between_teams_that_share_a_rank(
    team_ids: list[int],
    size: int,
) -> None:
    """Either of two level teams can come first, or take the last place alone."""
    ranks = {1: 1, 2: 2, 3: 2, 4: 4}

    assert Break(team_ids).follows(ranks, size)


@pytest.mark.parametrize(
    "team_ids",
    [
        pytest.param([1, 2, 4], id="passes over a better team"),
        pytest.param([3, 1, 2], id="puts a worse team first"),
        pytest.param([1, 1, 3], id="has a team twice"),
        pytest.param([1, 2, 5], id="has a team that cannot break"),
        pytest.param([1, 2], id="has too few teams"),
        pytest.param([1, 2, 3, 4], id="has too many teams"),
    ],
)
def test_break_is_the_best_teams_from_the_best(team_ids: list[int]) -> None:
    """Sharing a rank does not let a team break twice."""
    ranks = {1: 1, 2: 1, 3: 3, 4: 4}

    assert not Break(team_ids).follows(ranks, size=3)
