import itertools
import random
import secrets

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.british_parliamentary import Position
from tabbit.debating.british_parliamentary import PreliminaryDebate
from tabbit.debating.british_parliamentary import PreliminaryResult
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import TabbitTiedTeamsError
from tabbit.debating.british_parliamentary import TeamResult
from tabbit.debating.british_parliamentary import TeamScore
from tabbit.debating.british_parliamentary import TeamStanding
from tabbit.debating.british_parliamentary import draw
from tabbit.debating.british_parliamentary import rank_speakers
from tabbit.debating.british_parliamentary import rank_teams
from tabbit.debating.british_parliamentary import team_histories
from tabbit.debating.british_parliamentary._power_pairing.history import History
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.turnout import TabbitTeamCountError


def _result(
    *,
    og: tuple[int, int] = (80, 80),
    oo: tuple[int, int] = (75, 75),
    cg: tuple[int, int] = (70, 70),
    co: tuple[int, int] = (65, 65),
) -> PreliminaryResult:
    """Give the points of speakers 1 and 2 in opening government, and so on to 8."""
    return PreliminaryResult(
        speeches=frozendict(
            {
                Position.OPENING_GOVERNMENT: (Speech(1, og[0]), Speech(2, og[1])),
                Position.OPENING_OPPOSITION: (Speech(3, oo[0]), Speech(4, oo[1])),
                Position.CLOSING_GOVERNMENT: (Speech(5, cg[0]), Speech(6, cg[1])),
                Position.CLOSING_OPPOSITION: (Speech(7, co[0]), Speech(8, co[1])),
            },
        ),
    )


@given(
    teams=st.lists(
        st.builds(
            History,
            team_points=st.integers(0, 3),
            pull_ups=st.integers(0, 1),
            positions=st.dictionaries(
                st.sampled_from(Position),
                st.integers(1, 2),
            ).map(frozendict),
        ),
        min_size=12,
        max_size=12,
    ),
    rng=st.randoms(),
)
def test_draw_has_every_team_once(
    teams: list[History[Position]],
    rng: random.Random,
) -> None:
    """Every team is in exactly one debate of a draw, whatever the teams' histories."""
    debates = draw(dict(enumerate(teams)), rng.randrange)

    drawn = [*debate.positions.team_ids.values() for debate in debates]
    assert sorted(drawn) == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]


@pytest.mark.parametrize("team_count", [0, 5])
def test_draw_must_fill_every_debate(team_count: int) -> None:
    """Teams are not drawn when some debates would be short of teams."""
    histories = {team_id: History() for team_id in range(1, team_count + 1)}

    with pytest.raises(TabbitTeamCountError):
        draw(histories, secrets.randbelow)


def test_teams_pulled_up_least_are_pulled_up_first() -> None:
    """Teams 2 to 4 join the team that has points, as they have been up less often."""
    histories = {
        1: History(team_points=3),
        2: History(pull_ups=1),
        3: History(pull_ups=1),
        4: History(pull_ups=1),
        5: History(pull_ups=2),
        6: History(pull_ups=2),
        7: History(pull_ups=2),
        8: History(pull_ups=2),
    }

    first, second = draw(histories, random.Random(0).randrange)

    assert sorted(first.positions.team_ids.values()) == [1, 2, 3, 4]
    assert sorted(second.positions.team_ids.values()) == [5, 6, 7, 8]


def test_debates_are_listed_by_their_lowest_team() -> None:
    """An order that followed the points would show which debates have the top teams."""
    histories = {
        1: History(),
        2: History(),
        3: History(),
        4: History(),
        5: History(team_points=3),
        6: History(team_points=3),
        7: History(team_points=3),
        8: History(team_points=3),
    }

    first, second = draw(histories, random.Random(0).randrange)

    assert sorted(first.positions.team_ids.values()) == [1, 2, 3, 4]
    assert sorted(second.positions.team_ids.values()) == [5, 6, 7, 8]


def test_any_of_the_tied_teams_can_be_pulled_up() -> None:
    """Each set of tied teams that could fill the debate is pulled up in some draw."""
    histories = {
        1: History(team_points=3),
        2: History(),
        3: History(),
        4: History(),
        5: History(),
        6: History(),
        7: History(),
        8: History(),
    }

    pulled_up = set()
    for seed in range(500):
        debate, _ = draw(histories, random.Random(seed).randrange)
        pulled_up.add(frozenset(debate.positions.team_ids.values()) - {1})

    assert pulled_up == {
        frozenset(teams) for teams in itertools.combinations([2, 3, 4, 5, 6, 7, 8], 3)
    }


def test_new_teams_can_be_in_any_positions() -> None:
    """Teams without a history can be drawn in every order."""
    histories = {1: History(), 2: History(), 3: History(), 4: History()}

    orders = set()
    for seed in range(500):
        [debate] = draw(histories, random.Random(seed).randrange)
        orders.add(tuple(debate.positions.team_ids.values()))

    assert orders == set(itertools.permutations([1, 2, 3, 4]))


def test_history_adds_up_earlier_rounds() -> None:
    """In the second round, every team but the first meets one on more points."""
    og, oo, cg, co = Position
    first_round = PreliminaryDebate(
        positions=TeamPositions.in_order(Position, [1, 2, 3, 4]),
        outcome=_result(),
    )
    second_round = PreliminaryDebate(
        positions=TeamPositions.in_order(Position, [4, 3, 2, 1]),
        outcome=_result(),
    )

    histories = team_histories([1, 2, 3, 4], [[first_round], [second_round]])

    assert histories == {
        1: History(team_points=3, pull_ups=0, positions=frozendict({og: 1, co: 1})),
        2: History(team_points=3, pull_ups=1, positions=frozendict({oo: 1, cg: 1})),
        3: History(team_points=3, pull_ups=1, positions=frozendict({cg: 1, oo: 1})),
        4: History(team_points=3, pull_ups=1, positions=frozendict({co: 1, og: 1})),
    }


@pytest.mark.parametrize(
    "debates",
    [
        pytest.param([], id="not drawn"),
        pytest.param(
            [
                PreliminaryDebate(
                    positions=TeamPositions.in_order(Position, [1, 2, 3, 4]),
                    outcome=_result(),
                ),
                PreliminaryDebate(
                    positions=TeamPositions.in_order(Position, [5, 6, 7, 8]),
                ),
            ],
            id="missing one of two results",
        ),
    ],
)
def test_unfinished_round_has_no_history(
    debates: list[PreliminaryDebate],
) -> None:
    """Histories are only worked out once every debate in each round is decided."""
    with pytest.raises(TabbitRoundUnfinishedError):
        team_histories(range(1, 9), [debates])


@pytest.mark.parametrize("points", [50, 100])
def test_lowest_and_highest_points_are_allowed(points: int) -> None:
    assert Speech(speaker_id=1, points=points).points == points


@pytest.mark.parametrize("points", [49, 101])
def test_points_out_of_range_are_refused(points: int) -> None:
    with pytest.raises(TabbitResultError):
        Speech(speaker_id=1, points=points)


def test_result_needs_every_team() -> None:
    with pytest.raises(TabbitResultError):
        PreliminaryResult(
            speeches=frozendict(
                {
                    Position.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                    Position.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 79)),
                    Position.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                },
            ),
        )


def test_teams_cannot_tie() -> None:
    """Teams with the same total could not be ranked, so every tie is reported."""
    with pytest.raises(TabbitTiedTeamsError) as exc_info:
        _result(og=(75, 76), oo=(80, 71), cg=(71, 72), co=(70, 73))

    assert exc_info.value.ties == [
        [Position.OPENING_GOVERNMENT, Position.OPENING_OPPOSITION],
        [Position.CLOSING_GOVERNMENT, Position.CLOSING_OPPOSITION],
    ]


def test_points_for_each_place() -> None:
    """First to fourth place are worth 3, 2, 1, and 0 team points."""
    result = _result(og=(75, 76), oo=(80, 79), cg=(71, 72), co=(77, 77))

    assert result.team_results() == {
        Position.OPENING_GOVERNMENT: TeamResult(team_points=1, speaker_points=151),
        Position.OPENING_OPPOSITION: TeamResult(team_points=3, speaker_points=159),
        Position.CLOSING_GOVERNMENT: TeamResult(team_points=0, speaker_points=143),
        Position.CLOSING_OPPOSITION: TeamResult(team_points=2, speaker_points=154),
    }


def test_score_adds_up_results() -> None:
    """A score counts firsts and seconds, and adds up points."""
    score = TeamScore.from_results(
        [
            TeamResult(team_points=3, speaker_points=160),
            TeamResult(team_points=3, speaker_points=158),
            TeamResult(team_points=2, speaker_points=155),
            TeamResult(team_points=0, speaker_points=140),
        ],
        draw_strength=21,
    )

    assert score == TeamScore(
        team_points=8,
        speaker_points=613,
        firsts=2,
        seconds=1,
        draw_strength=21,
    )


@pytest.mark.parametrize(
    ("better", "worse"),
    [
        pytest.param(
            TeamScore(
                team_points=4,
                speaker_points=290,
                firsts=0,
                seconds=2,
                draw_strength=5,
            ),
            TeamScore(
                team_points=3,
                speaker_points=310,
                firsts=1,
                seconds=0,
                draw_strength=9,
            ),
            id="team points",
        ),
        pytest.param(
            TeamScore(
                team_points=3,
                speaker_points=310,
                firsts=0,
                seconds=1,
                draw_strength=5,
            ),
            TeamScore(
                team_points=3,
                speaker_points=300,
                firsts=1,
                seconds=0,
                draw_strength=9,
            ),
            id="speaker points",
        ),
        pytest.param(
            TeamScore(
                team_points=3,
                speaker_points=300,
                firsts=1,
                seconds=0,
                draw_strength=5,
            ),
            TeamScore(
                team_points=3,
                speaker_points=300,
                firsts=0,
                seconds=1,
                draw_strength=9,
            ),
            id="firsts",
        ),
        pytest.param(
            TeamScore(
                team_points=2,
                speaker_points=300,
                firsts=0,
                seconds=1,
                draw_strength=5,
            ),
            TeamScore(
                team_points=2,
                speaker_points=300,
                firsts=0,
                seconds=0,
                draw_strength=9,
            ),
            id="seconds",
        ),
        pytest.param(
            TeamScore(
                team_points=2,
                speaker_points=300,
                firsts=0,
                seconds=1,
                draw_strength=9,
            ),
            TeamScore(
                team_points=2,
                speaker_points=300,
                firsts=0,
                seconds=1,
                draw_strength=5,
            ),
            id="draw strength",
        ),
    ],
)
def test_ties_are_broken_in_order(better: TeamScore, worse: TeamScore) -> None:
    """Each tie-break only matters when the ones before it are level."""
    assert better > worse


def test_level_teams_share_a_rank() -> None:
    """If two teams share first place, the next team is third."""
    debates = [
        PreliminaryDebate(
            positions=TeamPositions.in_order(Position, [1, 2, 3, 4]),
            outcome=_result(),
        ),
        PreliminaryDebate(
            positions=TeamPositions.in_order(Position, [5, 6, 7, 8]),
            outcome=_result(),
        ),
    ]

    standings = rank_teams([1, 2, 3, 4, 5, 6, 7, 8], debates)

    assert [(team.rank, team.team_id) for team in standings] == [
        (1, 1),
        (1, 5),
        (3, 2),
        (3, 6),
        (5, 3),
        (5, 7),
        (7, 4),
        (7, 8),
    ]


def test_level_speakers_share_a_rank() -> None:
    """If two speakers share first place, the next speaker is third."""
    debate = PreliminaryDebate(
        positions=TeamPositions.in_order(Position, [1, 2, 3, 4]),
        outcome=_result(og=(80, 80), oo=(78, 76)),
    )

    standings = rank_speakers([1, 2, 3, 4], {1: debate})

    assert [(speaker.rank, speaker.speaker_id) for speaker in standings] == [
        (1, 1),
        (1, 2),
        (3, 3),
        (4, 4),
    ]


def test_speaker_has_no_points_before_their_debate_is_decided() -> None:
    """They are ranked all the same, as the round may still be on."""
    debate = PreliminaryDebate(positions=TeamPositions.in_order(Position, [1, 2, 3, 4]))

    [standing] = rank_speakers([1], {1: debate})

    assert standing.score.total == 0


def test_only_the_better_speech_counts_for_a_speaker_who_spoke_twice() -> None:
    """Speakers 1 and 3 gave both of their teams' speeches, so speaker 2 has 0."""
    debate = PreliminaryDebate(
        positions=TeamPositions.in_order(Position, [1, 2, 3, 4]),
        outcome=PreliminaryResult(
            speeches=frozendict(
                {
                    Position.OPENING_GOVERNMENT: (Speech(1, 76), Speech(1, 80)),
                    Position.OPENING_OPPOSITION: (Speech(3, 79), Speech(3, 75)),
                    Position.CLOSING_GOVERNMENT: (Speech(5, 73), Speech(6, 72)),
                    Position.CLOSING_OPPOSITION: (Speech(7, 71), Speech(8, 70)),
                },
            ),
        ),
    )

    standings = rank_speakers([1, 2, 3], {1: debate})

    assert [(speaker.speaker_id, speaker.score.total) for speaker in standings] == [
        (1, 80),
        (3, 79),
        (2, 0),
    ]


def test_draw_strength_splits_teams_level_on_results() -> None:
    """Draw strength adds up every team that was met, so one met twice counts twice."""
    drawn = [[1, 2, 3, 4], [5, 6, 7, 8], [2, 3, 6, 1], [7, 8, 4, 5]]
    debates = [
        PreliminaryDebate(
            positions=TeamPositions.in_order(Position, team_ids),
            outcome=_result(),
        )
        for team_ids in drawn
    ]

    standings = rank_teams([1, 2, 3, 4, 5, 6, 7, 8], debates)

    assert standings[2:4] == [
        TeamStanding(
            rank=3,
            team_id=1,
            score=TeamScore(
                team_points=3,
                speaker_points=290,
                firsts=1,
                seconds=0,
                draw_strength=20,
            ),
        ),
        TeamStanding(
            rank=4,
            team_id=5,
            score=TeamScore(
                team_points=3,
                speaker_points=290,
                firsts=1,
                seconds=0,
                draw_strength=16,
            ),
        ),
    ]
