import itertools
import random
import secrets

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import PreliminaryBallot
from tabbit.debating.british_parliamentary import PreliminaryDebate
from tabbit.debating.british_parliamentary import Result
from tabbit.debating.british_parliamentary import Seating
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import TabbitBallotError
from tabbit.debating.british_parliamentary import TabbitDebateError
from tabbit.debating.british_parliamentary import TabbitRoundUnfinishedError
from tabbit.debating.british_parliamentary import TabbitTiedTeamsError
from tabbit.debating.british_parliamentary import TeamScore
from tabbit.debating.british_parliamentary import TeamStanding
from tabbit.debating.british_parliamentary import UndecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import debates_by_importance
from tabbit.debating.british_parliamentary import draw
from tabbit.debating.british_parliamentary import rank_speakers
from tabbit.debating.british_parliamentary import rank_teams
from tabbit.debating.british_parliamentary import team_histories
from tabbit.debating.power_pairing.history import History
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError


@given(
    teams=st.lists(
        st.builds(
            History,
            team_points=st.integers(0, 3),
            pull_ups=st.integers(0, 1),
            positions=st.dictionaries(
                st.sampled_from(DebatePosition),
                st.integers(1, 2),
            ).map(frozendict),
        ),
        min_size=12,
        max_size=12,
    ),
    rng=st.randoms(),
)
def test_draw_has_every_team_once(
    teams: list[History[DebatePosition]],
    rng: random.Random,
) -> None:
    """Every team is in exactly one debate of a draw, whatever the teams' histories."""
    debates = draw(dict(enumerate(teams)), rng.randrange)

    drawn = [*debate.seating.team_ids.values() for debate in debates]
    assert sorted(drawn) == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]


def test_debate_needs_every_position() -> None:
    """A debate without a team in one of the positions is refused."""
    with pytest.raises(TabbitDebateError, match="every position"):
        Seating(
            frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                },
            ),
        )


def test_team_cannot_debate_itself() -> None:
    """A debate with the same team in two positions is refused."""
    with pytest.raises(TabbitDebateError, match="two positions"):
        Seating(
            frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                    DebatePosition.CLOSING_OPPOSITION: 1,
                },
            ),
        )


def test_only_a_team_in_the_debate_can_be_pulled_up() -> None:
    """A debate that says a team outside it was pulled up is refused."""
    with pytest.raises(TabbitDebateError, match="pulled up"):
        UndecidedPreliminaryDebate(
            seating=Seating(frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True))),
            pulled_up=frozenset({5}),
        )


@pytest.mark.parametrize("team_count", [0, 5])
def test_draw_must_fill_every_debate(team_count: int) -> None:
    """Teams are not drawn when some debates would be short of teams."""
    histories = {team_id: History() for team_id in range(1, team_count + 1)}

    with pytest.raises(TabbitTeamCountError):
        draw(histories, secrets.randbelow)


def test_teams_pulled_up_least_are_pulled_up_first() -> None:
    """The draw records them as pulled up, so that the next draw can count them."""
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

    assert sorted(first.seating.team_ids.values()) == [1, 2, 3, 4]
    assert first.pulled_up == {2, 3, 4}
    assert sorted(second.seating.team_ids.values()) == [5, 6, 7, 8]
    assert second.pulled_up == set()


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

    assert sorted(first.seating.team_ids.values()) == [1, 2, 3, 4]
    assert sorted(second.seating.team_ids.values()) == [5, 6, 7, 8]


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

    pulled_up = {
        draw(histories, random.Random(seed).randrange)[0].pulled_up
        for seed in range(500)
    }

    assert pulled_up == {
        frozenset(teams) for teams in itertools.combinations([2, 3, 4, 5, 6, 7, 8], 3)
    }


def test_new_teams_can_be_in_any_positions() -> None:
    """Teams without a history can be seated in every order."""
    histories = {1: History(), 2: History(), 3: History(), 4: History()}

    seated = {
        tuple(
            draw(histories, random.Random(seed).randrange)[0].seating.team_ids.values()
        )
        for seed in range(500)
    }

    assert seated == set(itertools.permutations([1, 2, 3, 4]))


def test_history_adds_up_earlier_rounds() -> None:
    """Pull-ups are counted as recorded, as a corrected ballot can change the points."""
    og, oo, cg, co = DebatePosition
    ballot = PreliminaryBallot(
        speeches=frozendict(
            {
                og: (Speech(1, 80), Speech(2, 80)),
                oo: (Speech(3, 75), Speech(4, 75)),
                cg: (Speech(5, 70), Speech(6, 70)),
                co: (Speech(7, 65), Speech(8, 65)),
            },
        ),
    )
    first_round = DecidedPreliminaryDebate(
        seating=Seating(frozendict({og: 1, oo: 2, cg: 3, co: 4})),
        ballot=ballot,
    )
    second_round = DecidedPreliminaryDebate(
        seating=Seating(frozendict({og: 4, oo: 3, cg: 2, co: 1})),
        pulled_up=frozenset({4}),
        ballot=ballot,
    )

    histories = team_histories([1, 2, 3, 4], [[second_round], [first_round]])

    assert histories == {
        1: History(team_points=3, pull_ups=0, positions=frozendict({og: 1, co: 1})),
        2: History(team_points=3, pull_ups=0, positions=frozendict({oo: 1, cg: 1})),
        3: History(team_points=3, pull_ups=0, positions=frozendict({cg: 1, oo: 1})),
        4: History(team_points=3, pull_ups=1, positions=frozendict({co: 1, og: 1})),
    }


@pytest.mark.parametrize(
    "debates",
    [
        pytest.param([], id="not drawn"),
        pytest.param(
            [
                DecidedPreliminaryDebate(
                    seating=Seating(
                        frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True))
                    ),
                    ballot=PreliminaryBallot(
                        speeches=frozendict(
                            zip(
                                DebatePosition,
                                [
                                    (Speech(1, 80), Speech(2, 80)),
                                    (Speech(3, 75), Speech(4, 75)),
                                    (Speech(5, 70), Speech(6, 70)),
                                    (Speech(7, 65), Speech(8, 65)),
                                ],
                                strict=True,
                            ),
                        ),
                    ),
                ),
                UndecidedPreliminaryDebate(
                    seating=Seating(
                        frozendict(zip(DebatePosition, [5, 6, 7, 8], strict=True)),
                    ),
                ),
            ],
            id="missing one of two ballots",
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
    """A speech can be given 50 or 100 points."""
    assert Speech(speaker_id=1, points=points).points == points


@pytest.mark.parametrize("points", [49, 101])
def test_points_out_of_range_are_refused(points: int) -> None:
    """Points below 50 or above 100 are refused."""
    with pytest.raises(TabbitBallotError, match="from 50 to 100"):
        Speech(speaker_id=1, points=points)


def test_ballot_needs_every_team() -> None:
    """A ballot without one of the teams is refused."""
    with pytest.raises(TabbitBallotError, match="all four teams"):
        PreliminaryBallot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 79)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                },
            ),
        )


def test_teams_cannot_tie() -> None:
    """Teams with the same total could not be ranked, so every tie is reported."""
    with pytest.raises(TabbitTiedTeamsError) as raised:
        PreliminaryBallot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 71)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                    DebatePosition.CLOSING_OPPOSITION: (Speech(7, 70), Speech(8, 73)),
                },
            ),
        )

    assert raised.value.ties == [
        [DebatePosition.OPENING_GOVERNMENT, DebatePosition.OPENING_OPPOSITION],
        [DebatePosition.CLOSING_GOVERNMENT, DebatePosition.CLOSING_OPPOSITION],
    ]


def test_points_for_each_place() -> None:
    """First to fourth place are worth 3, 2, 1, and 0 team points."""
    ballot = PreliminaryBallot(
        speeches=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: (Speech(1, 75), Speech(2, 76)),
                DebatePosition.OPENING_OPPOSITION: (Speech(3, 80), Speech(4, 79)),
                DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 71), Speech(6, 72)),
                DebatePosition.CLOSING_OPPOSITION: (Speech(7, 77), Speech(8, 77)),
            },
        ),
    )

    assert ballot.results() == {
        DebatePosition.OPENING_GOVERNMENT: Result(team_points=1, speaker_points=151),
        DebatePosition.OPENING_OPPOSITION: Result(team_points=3, speaker_points=159),
        DebatePosition.CLOSING_GOVERNMENT: Result(team_points=0, speaker_points=143),
        DebatePosition.CLOSING_OPPOSITION: Result(team_points=2, speaker_points=154),
    }


def test_score_adds_up_results() -> None:
    """A score counts firsts and seconds, and adds up points."""
    score = TeamScore.from_results(
        [
            Result(team_points=3, speaker_points=160),
            Result(team_points=3, speaker_points=158),
            Result(team_points=2, speaker_points=155),
            Result(team_points=0, speaker_points=140),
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
    ballot = PreliminaryBallot(
        speeches=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: (Speech(1, 80), Speech(2, 80)),
                DebatePosition.OPENING_OPPOSITION: (Speech(3, 75), Speech(4, 75)),
                DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 70), Speech(6, 70)),
                DebatePosition.CLOSING_OPPOSITION: (Speech(7, 65), Speech(8, 65)),
            },
        ),
    )
    first_debate = DecidedPreliminaryDebate(
        seating=Seating(
            frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                    DebatePosition.CLOSING_OPPOSITION: 4,
                },
            ),
        ),
        ballot=ballot,
    )
    second_debate = DecidedPreliminaryDebate(
        seating=Seating(
            frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 5,
                    DebatePosition.OPENING_OPPOSITION: 6,
                    DebatePosition.CLOSING_GOVERNMENT: 7,
                    DebatePosition.CLOSING_OPPOSITION: 8,
                },
            ),
        ),
        ballot=ballot,
    )

    standings = rank_teams([1, 2, 3, 4, 5, 6, 7, 8], [first_debate, second_debate])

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
    debate = DecidedPreliminaryDebate(
        seating=Seating(
            frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                    DebatePosition.CLOSING_OPPOSITION: 4,
                },
            ),
        ),
        ballot=PreliminaryBallot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 80), Speech(2, 80)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 78), Speech(4, 76)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 76), Speech(6, 70)),
                    DebatePosition.CLOSING_OPPOSITION: (Speech(7, 71), Speech(8, 70)),
                },
            ),
        ),
    )

    standings = rank_speakers([1, 2, 3, 4, 5, 6, 7, 8], {1: debate})

    assert [(speaker.rank, speaker.speaker_id) for speaker in standings] == [
        (1, 1),
        (1, 2),
        (3, 3),
        (4, 4),
        (4, 5),
        (6, 7),
        (7, 6),
        (7, 8),
    ]


def test_only_the_better_speech_counts_for_a_speaker_who_spoke_twice() -> None:
    """Speakers 1 and 3 gave both of their teams' speeches, so their partners have 0."""
    debate = DecidedPreliminaryDebate(
        seating=Seating(
            frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: 1,
                    DebatePosition.OPENING_OPPOSITION: 2,
                    DebatePosition.CLOSING_GOVERNMENT: 3,
                    DebatePosition.CLOSING_OPPOSITION: 4,
                },
            ),
        ),
        ballot=PreliminaryBallot(
            speeches=frozendict(
                {
                    DebatePosition.OPENING_GOVERNMENT: (Speech(1, 76), Speech(1, 80)),
                    DebatePosition.OPENING_OPPOSITION: (Speech(3, 79), Speech(3, 75)),
                    DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 73), Speech(6, 72)),
                    DebatePosition.CLOSING_OPPOSITION: (Speech(7, 71), Speech(8, 70)),
                },
            ),
        ),
    )

    standings = rank_speakers([1, 2, 3, 4, 5, 6, 7, 8], {1: debate})

    assert [
        (speaker.rank, speaker.speaker_id, speaker.score.total) for speaker in standings
    ] == [
        (1, 1, 80),
        (2, 3, 79),
        (3, 5, 73),
        (4, 6, 72),
        (5, 7, 71),
        (6, 8, 70),
        (7, 2, 0),
        (7, 4, 0),
    ]


def test_draw_strength_splits_teams_level_on_results() -> None:
    """Draw strength adds up every team that was met, so one met twice counts twice."""
    ballot = PreliminaryBallot(
        speeches=frozendict(
            {
                DebatePosition.OPENING_GOVERNMENT: (Speech(1, 80), Speech(2, 80)),
                DebatePosition.OPENING_OPPOSITION: (Speech(3, 75), Speech(4, 75)),
                DebatePosition.CLOSING_GOVERNMENT: (Speech(5, 70), Speech(6, 70)),
                DebatePosition.CLOSING_OPPOSITION: (Speech(7, 65), Speech(8, 65)),
            },
        ),
    )
    debates = [
        DecidedPreliminaryDebate(
            seating=Seating(frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True))),
            ballot=ballot,
        ),
        DecidedPreliminaryDebate(
            seating=Seating(frozendict(zip(DebatePosition, [5, 6, 7, 8], strict=True))),
            ballot=ballot,
        ),
        DecidedPreliminaryDebate(
            seating=Seating(frozendict(zip(DebatePosition, [2, 3, 6, 1], strict=True))),
            ballot=ballot,
        ),
        DecidedPreliminaryDebate(
            seating=Seating(frozendict(zip(DebatePosition, [7, 8, 4, 5], strict=True))),
            ballot=ballot,
        ),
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


def test_debates_whose_teams_have_as_many_points_are_as_important() -> None:
    """Speaker points do not decide between them, and they stay in the order given."""
    winner = TeamScore(
        team_points=3,
        speaker_points=150,
        firsts=1,
        seconds=0,
        draw_strength=2,
    )
    best_winner = TeamScore(
        team_points=3,
        speaker_points=160,
        firsts=1,
        seconds=0,
        draw_strength=2,
    )
    second = TeamScore(
        team_points=2,
        speaker_points=140,
        firsts=0,
        seconds=1,
        draw_strength=3,
    )
    last = TeamScore(
        team_points=0,
        speaker_points=140,
        firsts=0,
        seconds=0,
        draw_strength=5,
    )
    standings = [
        TeamStanding(rank=1, team_id=1, score=best_winner),
        TeamStanding(rank=2, team_id=2, score=winner),
        TeamStanding(rank=3, team_id=3, score=second),
        TeamStanding(rank=3, team_id=4, score=second),
        TeamStanding(rank=5, team_id=5, score=last),
        TeamStanding(rank=5, team_id=6, score=last),
    ]

    by_importance = debates_by_importance(
        {20: [2, 5], 30: [1, 6], 40: [3, 4]},
        standings,
    )

    assert by_importance == [[40], [20, 30]]
