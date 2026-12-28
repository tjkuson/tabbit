from collections.abc import Collection
from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction

import pytest

from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.wsdc import BallotCount
from tabbit.debating.wsdc import DrawMethod
from tabbit.debating.wsdc import EliminationDebate
from tabbit.debating.wsdc import Forfeit
from tabbit.debating.wsdc import JudgeBallot
from tabbit.debating.wsdc import JudgedTeamResult
from tabbit.debating.wsdc import NoSeniorJudge
from tabbit.debating.wsdc import PanelDecision
from tabbit.debating.wsdc import PreliminaryDebate
from tabbit.debating.wsdc import ReplyMarks
from tabbit.debating.wsdc import Side
from tabbit.debating.wsdc import Sides
from tabbit.debating.wsdc import SpeechKind
from tabbit.debating.wsdc import SubstantiveMarks
from tabbit.debating.wsdc import TabbitMarksError
from tabbit.debating.wsdc import TabbitNoSeniorJudgeError
from tabbit.debating.wsdc import TabbitNoWinnerError
from tabbit.debating.wsdc import TabbitRepeatedSpeakerError
from tabbit.debating.wsdc import TabbitSpeakerNotAnnouncedError
from tabbit.debating.wsdc import TabbitSpeechTotalError
from tabbit.debating.wsdc import TabbitTiedBallotError
from tabbit.debating.wsdc import TeamMarks
from tabbit.debating.wsdc import TeamScore
from tabbit.debating.wsdc import TeamSpeakers
from tabbit.debating.wsdc import TeamStanding
from tabbit.debating.wsdc import Walkover
from tabbit.debating.wsdc import WalkoverTeamResult
from tabbit.debating.wsdc import rank_speakers
from tabbit.debating.wsdc import rank_teams


def _main_speech(total: int) -> SubstantiveMarks:
    return SubstantiveMarks(
        style=Fraction(28),
        content=Fraction(total - 42),
        strategy=Fraction(14),
        points_of_information=Fraction(0),
    )


def _marks(first: int, second: int, third: int, reply: int) -> TeamMarks:
    """Give the total for each speech. The average is 70, or 35 for the reply."""
    return TeamMarks(
        substantive=(_main_speech(first), _main_speech(second), _main_speech(third)),
        reply=ReplyMarks(
            style=Fraction(14),
            content=Fraction(reply - 21),
            strategy=Fraction(7),
        ),
    )


def _votes(*, proposition: int, opposition: int) -> list[JudgeBallot]:
    """List the ballots for the proposition, and then those for the opposition."""
    winner = _marks(71, 70, 70, 35)
    loser = _marks(70, 70, 70, 35)
    return [
        *[JudgeBallot(Sides(proposition=winner, opposition=loser))] * proposition,
        *[JudgeBallot(Sides(proposition=loser, opposition=winner))] * opposition,
    ]


def _decision(
    ballots: Sequence[JudgeBallot],
    *,
    absent: Collection[int] = (),
    senior_judge_id: JudgeId | NoSeniorJudge = NoSeniorJudge,
) -> PanelDecision:
    """Number the judges from 1, in the order of their ballots."""
    return PanelDecision(
        absent=frozenset(JudgeId(judge_id) for judge_id in absent),
        senior_judge_id=senior_judge_id,
        speakers=Sides(
            TeamSpeakers(announced=(11, 12, 13), substantive=(11, 12, 13), reply=11),
            TeamSpeakers(announced=(21, 22, 23), substantive=(21, 22, 23), reply=21),
        ),
        by_judge=frozendict(
            {JudgeId(number): ballot for number, ballot in enumerate(ballots, start=1)},
        ),
    )


def _debate(
    proposition: int,
    opposition: int,
    outcome: PanelDecision | Walkover | Forfeit,
) -> PreliminaryDebate:
    return PreliminaryDebate(
        positions=TeamPositions.in_order(Side, [proposition, opposition]),
        outcome=outcome,
    )


def test_speech_has_marks_for_its_speakers_points_of_information() -> None:
    speech = SubstantiveMarks(
        style=Fraction(29),
        content=Fraction(28),
        strategy=Fraction(14),
        points_of_information=Fraction("1.5"),
    )

    assert speech.total == Fraction("72.5")


@pytest.mark.parametrize(
    ("style", "content", "strategy"),
    [
        pytest.param(Fraction(33), Fraction(28), Fraction(14), id="style"),
        pytest.param(Fraction(28), Fraction(23), Fraction(14), id="content"),
        pytest.param(Fraction(28), Fraction(28), Fraction(17), id="strategy"),
        pytest.param(Fraction("28.25"), Fraction(28), Fraction(14), id="quarter mark"),
    ],
)
def test_marks_outside_the_judging_schedule_are_refused(
    style: Fraction,
    content: Fraction,
    strategy: Fraction,
) -> None:
    """Style and content have 24 to 32 marks and strategy has 12 to 16, in halves."""
    with pytest.raises(TabbitMarksError):
        SubstantiveMarks(
            style=style,
            content=content,
            strategy=strategy,
            points_of_information=Fraction(0),
        )


@pytest.mark.parametrize(
    ("style", "content", "strategy", "points_of_information"),
    [
        pytest.param(32, 32, 16, Fraction("0.5"), id="best speech"),
        pytest.param(24, 24, 12, Fraction("-0.5"), id="worst speech"),
    ],
)
def test_speech_has_from_60_to_80_marks(
    style: int,
    content: int,
    strategy: int,
    points_of_information: Fraction,
) -> None:
    """Points of information cannot take it out of that range."""
    with pytest.raises(TabbitSpeechTotalError):
        SubstantiveMarks(
            style=Fraction(style),
            content=Fraction(content),
            strategy=Fraction(strategy),
            points_of_information=points_of_information,
        )


def test_reply_is_marked_out_of_half_as_much() -> None:
    """The marks for an average main speech are too high for a reply."""
    with pytest.raises(TabbitMarksError):
        ReplyMarks(style=Fraction(28), content=Fraction(28), strategy=Fraction(14))


def test_judge_cannot_give_a_draw() -> None:
    with pytest.raises(TabbitTiedBallotError):
        JudgeBallot(Sides(_marks(70, 71, 72, 35), _marks(72, 71, 70, 35)))


def test_debate_is_won_by_votes_and_not_by_scores() -> None:
    """By rule 11.6, most judges decide, and one who disagrees counts for the score."""
    narrow_win = JudgeBallot(Sides(_marks(71, 70, 70, 35), _marks(70, 70, 70, 35)))
    clear_loss = JudgeBallot(Sides(_marks(71, 70, 70, 35), _marks(74, 74, 74, 35)))
    decision = _decision([narrow_win, narrow_win, clear_loss])

    results = decision.team_results(TeamPositions.in_order(Side, [1, 2]))

    assert results == {
        1: JudgedTeamResult(
            ballots_for=2,
            ballots_against=1,
            votes_for=2,
            votes_against=1,
            score=Fraction(246),
        ),
        2: JudgedTeamResult(
            ballots_for=1,
            ballots_against=2,
            votes_for=1,
            votes_against=2,
            score=Fraction(249),
        ),
    }


@pytest.mark.parametrize(
    ("proposition", "opposition", "absent", "ballots"),
    [
        pytest.param(2, 0, [3], (3, 0), id="two of three judges agree"),
        pytest.param(4, 0, [5], (5, 0), id="four of five judges agree"),
        pytest.param(3, 1, [5], (4, 1), id="one judge of four disagrees"),
        pytest.param(4, 2, [7], (5, 2), id="two judges of six disagree"),
        pytest.param(1, 0, [2, 3], (3, 0), id="only one judge of three is left"),
    ],
)
def test_missing_judge_counts_for_the_winner(
    proposition: int,
    opposition: int,
    absent: list[int],
    ballots: tuple[int, int],
) -> None:
    """All but the last are examples that rule 11.9 gives."""
    votes = _votes(proposition=proposition, opposition=opposition)
    decision = _decision(votes, absent=absent)

    results = decision.team_results(TeamPositions.in_order(Side, [1, 2]))

    assert (results[1].ballots_for, results[1].ballots_against) == ballots


def test_senior_judge_has_the_casting_vote() -> None:
    """In example 5 of rule 11.9, one judge of five is missing and the rest split 2-2."""
    votes = _votes(proposition=2, opposition=2)
    decision = _decision(votes, absent=[5], senior_judge_id=JudgeId(4))

    results = decision.team_results(TeamPositions.in_order(Side, [1, 2]))

    assert (results[2].ballots_for, results[2].ballots_against) == (3, 2)


def test_team_ahead_without_most_of_the_panel_wins_by_one_ballot() -> None:
    """Rule 11.9 does not say what happens if two judges of five are missing."""
    decision = _decision(_votes(proposition=2, opposition=1), absent=[4, 5])

    results = decision.team_results(TeamPositions.in_order(Side, [1, 2]))

    assert (results[1].ballots_for, results[1].ballots_against) == (3, 2)


def test_split_ballots_need_a_senior_judge() -> None:
    with pytest.raises(TabbitNoSeniorJudgeError):
        _decision(_votes(proposition=1, opposition=1))


def test_decision_needs_a_ballot() -> None:
    """A senior judge would not settle it, as nobody voted."""
    with pytest.raises(TabbitResultError, match="At least one judge"):
        _decision([], absent=[1, 2, 3])


def test_senior_judge_has_to_give_a_ballot() -> None:
    with pytest.raises(TabbitResultError):
        _decision(_votes(proposition=2, opposition=0), senior_judge_id=JudgeId(3))


@pytest.mark.parametrize(
    ("judge_count", "ballots"),
    [
        pytest.param(1, (3, 0), id="fewer than three judges"),
        pytest.param(4, (5, 0), id="even number of judges"),
    ],
)
def test_panel_that_was_too_small_counts_as_one_with_judges_missing(
    judge_count: int,
    ballots: tuple[int, int],
) -> None:
    """By rule 11.2, a panel has an odd number of judges and at least three."""
    decision = _decision(_votes(proposition=judge_count, opposition=0))

    results = decision.team_results(TeamPositions.in_order(Side, [1, 2]))

    assert (results[1].ballots_for, results[1].ballots_against) == ballots


def test_team_announces_three_different_speakers() -> None:
    with pytest.raises(TabbitRepeatedSpeakerError):
        TeamSpeakers(announced=(11, 11, 13), substantive=(11, 11, 13), reply=11)


@pytest.mark.parametrize(
    ("substantive", "reply"),
    [
        pytest.param((11, 14, 13), 11, id="main speech"),
        pytest.param((11, 12, 13), 14, id="reply"),
    ],
)
def test_only_announced_speakers_speak(
    substantive: tuple[int, int, int],
    reply: int,
) -> None:
    """By rule 5.3(a), a fourth speaker cannot even be a substitute."""
    with pytest.raises(TabbitSpeakerNotAnnouncedError):
        TeamSpeakers(announced=(11, 12, 13), substantive=substantive, reply=reply)


@pytest.mark.parametrize(
    ("substantive", "reply", "substitute_speeches"),
    [
        pytest.param((11, 12, 13), 12, 0, id="second speaker replies"),
        pytest.param((11, 12, 13), 13, 1, id="third speaker replies"),
        pytest.param((11, 13, 13), 11, 1, id="third speaker gives second speech"),
    ],
)
def test_speech_in_the_place_of_another_speaker_is_a_substitute_speech(
    substantive: tuple[int, int, int],
    reply: int,
    substitute_speeches: int,
) -> None:
    """By rule 5.2(e), the reply is for the first or the second speaker to give."""
    speakers = TeamSpeakers(
        announced=(11, 12, 13),
        substantive=substantive,
        reply=reply,
    )

    assert speakers.substitute_speeches == substitute_speeches


def test_team_with_two_substitute_speeches_cannot_break() -> None:
    """Rule 7.1(c) allows a team one over all the preliminary rounds."""
    substituted = TeamSpeakers(
        announced=(11, 12, 13),
        substantive=(11, 13, 13),
        reply=11,
    )
    decision = replace(
        _decision(_votes(proposition=3, opposition=0)),
        speakers=Sides(substituted, substituted),
    )
    debates = [_debate(1, 2, decision), _debate(1, 3, decision)]

    standings = rank_teams([1, 2, 3], debates, BallotCount.EVERY_BALLOT)

    assert {
        standing.team_id: standing.has_too_many_substitutes for standing in standings
    } == {1: True, 2: False, 3: False}


@pytest.mark.parametrize(
    ("better", "worse"),
    [
        pytest.param(
            TeamScore(wins=2, ballots=Fraction(4), average_score=Fraction(240)),
            TeamScore(wins=1, ballots=Fraction(5), average_score=Fraction(250)),
            id="wins",
        ),
        pytest.param(
            TeamScore(wins=1, ballots=Fraction(5), average_score=Fraction(240)),
            TeamScore(wins=1, ballots=Fraction(4), average_score=Fraction(250)),
            id="ballots",
        ),
        pytest.param(
            TeamScore(wins=1, ballots=Fraction(4), average_score=Fraction(250)),
            TeamScore(wins=1, ballots=Fraction(4), average_score=Fraction(240)),
            id="average score",
        ),
    ],
)
def test_ties_are_broken_in_the_order_of_rule_7_1(
    better: TeamScore,
    worse: TeamScore,
) -> None:
    assert better > worse


def test_walkover_is_a_win_by_three_ballots_that_leaves_the_average_score() -> None:
    """By section 4.5 of the power-pairing procedures, the absent team loses 3-0."""
    debates = [
        _debate(1, 2, _decision(_votes(proposition=2, opposition=1))),
        _debate(1, 2, Walkover(frozenset({2}))),
    ]

    standings = rank_teams([1, 2], debates, BallotCount.EVERY_BALLOT)

    assert standings == [
        TeamStanding(
            rank=1,
            team_id=1,
            score=TeamScore(
                wins=2,
                ballots=Fraction(5),
                average_score=Fraction(737, 3),
            ),
            pending_forfeits=0,
            substitute_speeches=0,
        ),
        TeamStanding(
            rank=2,
            team_id=2,
            score=TeamScore(
                wins=0,
                ballots=Fraction(1),
                average_score=Fraction(736, 3),
            ),
            pending_forfeits=0,
            substitute_speeches=0,
        ),
    ]


def test_teams_that_are_both_absent_both_lose() -> None:
    """By section 4.6 of the Procedures for Power-Pairing, each is beaten 3-0."""
    walkover = Walkover(frozenset({1, 2}))

    results = walkover.team_results(TeamPositions.in_order(Side, [1, 2]))

    assert results == {1: WalkoverTeamResult.lost(), 2: WalkoverTeamResult.lost()}


def test_walkover_needs_an_absent_team() -> None:
    """Both teams would win it by three ballots."""
    with pytest.raises(TabbitResultError):
        Walkover(frozenset())


def test_forfeit_needs_a_team_that_withdrew() -> None:
    with pytest.raises(TabbitResultError):
        Forfeit(frozenset(), DrawnInAdvance())


@pytest.mark.parametrize(
    ("ballot_count", "ballots"),
    [
        pytest.param(BallotCount.EVERY_BALLOT, [4, 1], id="every ballot"),
        pytest.param(
            BallotCount.OUT_OF_THREE,
            [Fraction("2.4"), Fraction("0.6")],
            id="out of three",
        ),
    ],
)
def test_tournament_can_count_each_debate_out_of_three_ballots(
    ballot_count: BallotCount,
    ballots: list[Fraction],
) -> None:
    """A win by a panel of five would otherwise be worth more than one by three."""
    decision = _decision(_votes(proposition=4, opposition=1))

    standings = rank_teams([1, 2], [_debate(1, 2, decision)], ballot_count)

    assert [standing.score.ballots for standing in standings] == ballots


def test_elimination_debate_must_have_a_winner() -> None:
    """Nobody would advance if both teams were absent."""
    with pytest.raises(TabbitNoWinnerError):
        EliminationDebate(
            positions=TeamPositions.in_order(Side, [1, 2]),
            outcome=Walkover(frozenset({1, 2})),
        )


def test_speakers_are_ranked_by_their_average_over_debates() -> None:
    """Each that was held counts as much, however many judges it had."""
    opposition = _marks(70, 70, 70, 35)
    two_judges = JudgeBallot(Sides(_marks(70, 72, 70, 35), opposition))
    one_judge = JudgeBallot(Sides(_marks(74, 71, 70, 35), opposition))
    debates = {
        1: _debate(1, 2, _decision([two_judges, two_judges])),
        2: _debate(1, 2, _decision([one_judge])),
        3: _debate(1, 2, Walkover(frozenset({2}))),
    }

    standings = rank_speakers([11, 12], debates, SpeechKind.SUBSTANTIVE)

    assert [
        (standing.rank, standing.speaker_id, standing.score.average)
        for standing in standings
    ] == [(1, 11, 72), (2, 12, Fraction("71.5"))]


def test_substitute_speech_counts_for_no_speaker() -> None:
    """By rule 5.3(c), speaker 13 is only ranked by the speech in their own place."""
    ballot = JudgeBallot(Sides(_marks(70, 74, 71, 35), _marks(70, 70, 70, 35)))
    decision = replace(
        _decision([ballot]),
        speakers=Sides(
            TeamSpeakers(announced=(11, 12, 13), substantive=(11, 13, 13), reply=11),
            TeamSpeakers(announced=(21, 22, 23), substantive=(21, 22, 23), reply=21),
        ),
    )
    debates = {1: _debate(1, 2, decision)}

    standings = rank_speakers([12, 13], debates, SpeechKind.SUBSTANTIVE)

    assert [
        (standing.speaker_id, standing.score.average) for standing in standings
    ] == [(13, 71)]


def test_reply_by_a_third_speaker_is_not_ranked() -> None:
    """By rule 5.2(e), the reply was for one of the others to give."""
    decision = replace(
        _decision(_votes(proposition=3, opposition=0)),
        speakers=Sides(
            TeamSpeakers(announced=(11, 12, 13), substantive=(11, 12, 13), reply=13),
            TeamSpeakers(announced=(21, 22, 23), substantive=(21, 22, 23), reply=22),
        ),
    )
    debates = {1: _debate(1, 2, decision)}

    standings = rank_speakers([13, 22], debates, SpeechKind.REPLY)

    assert [
        (standing.speaker_id, standing.score.average) for standing in standings
    ] == [(22, 35)]


@pytest.mark.parametrize(
    ("other_debates", "wins", "ballots"),
    [
        pytest.param([(5, 0)], 2, 8, id="three ballots at most"),
        pytest.param([(3, 0), (3, 0)], 3, 9, id="three ballots"),
        pytest.param([(2, 1), (2, 1), (1, 2)], 3, 7, id="two ballots"),
        pytest.param([(3, 0), (0, 3)], 1, 4, id="one ballot"),
        pytest.param([(1, 2), (0, 3)], 0, 1, id="no ballots"),
        pytest.param([], 0, 0, id="no other debates"),
    ],
)
def test_team_beats_one_that_withdrew_if_it_wins_most_of_its_other_debates(
    other_debates: list[tuple[int, int]],
    wins: int,
    ballots: int,
) -> None:
    """By rule 6.4(d), it also has the average of its ballots in those, rounded."""
    held = [
        _debate(
            1,
            2,
            _decision(_votes(proposition=won, opposition=lost)),
        )
        for won, lost in other_debates
    ]
    forfeited = _debate(1, 3, Forfeit(frozenset({3}), DrawnInAdvance()))

    standings = rank_teams(
        [1, 2, 3],
        [*held, forfeited],
        BallotCount.EVERY_BALLOT,
    )

    [score] = [standing.score for standing in standings if standing.team_id == 1]
    assert (score.wins, score.ballots) == (wins, ballots)


def test_forfeit_counts_once_the_other_debates_are_decided() -> None:
    """Team 1 would otherwise go down by a win if it lost to team 4."""
    debates = [
        _debate(1, 2, _decision(_votes(proposition=3, opposition=0))),
        _debate(1, 3, Forfeit(frozenset({3}), DrawnInAdvance())),
        PreliminaryDebate(positions=TeamPositions.in_order(Side, [1, 4])),
    ]

    standings = rank_teams([1, 2, 3, 4], debates, BallotCount.EVERY_BALLOT)

    [standing] = [standing for standing in standings if standing.team_id == 1]
    assert (standing.score.wins, standing.score.ballots) == (1, 3)
    assert standing.pending_forfeits == 1


def test_withdrawal_from_rounds_drawn_in_turn_gives_a_walkover() -> None:
    """By rule 6.4(e), the opponent wins 3-0, though here it lost its other debate."""
    debates = [
        _debate(1, 2, _decision(_votes(proposition=0, opposition=3))),
        _debate(1, 3, Forfeit(frozenset({3}), DrawnRoundByRound(seeded_rounds=2))),
    ]

    standings = rank_teams([1, 2, 3], debates, BallotCount.EVERY_BALLOT)

    [score] = [standing.score for standing in standings if standing.team_id == 1]
    assert (score.wins, score.ballots) == (1, 3)


@pytest.mark.parametrize(
    ("draw_method", "team_count", "schedule"),
    [
        pytest.param(
            DrawMethod.BY_TEAM_COUNT,
            23,
            DrawnInAdvance(),
            id="23 teams",
        ),
        pytest.param(
            DrawMethod.BY_TEAM_COUNT,
            24,
            DrawnRoundByRound(seeded_rounds=2),
            id="24 teams",
        ),
        pytest.param(
            DrawMethod.IN_ADVANCE,
            24,
            DrawnInAdvance(),
            id="24 teams by choice",
        ),
        pytest.param(
            DrawMethod.ROUND_BY_ROUND,
            23,
            DrawnRoundByRound(seeded_rounds=2),
            id="23 teams by choice",
        ),
    ],
)
def test_fewer_than_24_teams_are_drawn_in_advance_unless_the_tournament_differs(
    draw_method: DrawMethod,
    team_count: int,
    schedule: DrawSchedule,
) -> None:
    """The numbers are those of rules 6.2 and 6.3."""
    assert draw_method.schedule(team_count) == schedule
