from collections.abc import Collection
from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction

import pytest

from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.formats.australs import BallotSet
from tabbit.debating.formats.australs import EliminationDebate
from tabbit.debating.formats.australs import IronPersonPermission
from tabbit.debating.formats.australs import IronPersonWithoutPermission
from tabbit.debating.formats.australs import JudgedTeamResult
from tabbit.debating.formats.australs import MarkingScale
from tabbit.debating.formats.australs import NotIronPerson
from tabbit.debating.formats.australs import PanelDecision
from tabbit.debating.formats.australs import PreliminaryDebate
from tabbit.debating.formats.australs import RefusedMark
from tabbit.debating.formats.australs import Regulations
from tabbit.debating.formats.australs import Side
from tabbit.debating.formats.australs import Tab
from tabbit.debating.formats.australs import TabbitIronPersonError
from tabbit.debating.formats.australs import TabbitIronPersonPermissionError
from tabbit.debating.formats.australs import TabbitMarkLimitError
from tabbit.debating.formats.australs import TabbitMarksNotAllowedError
from tabbit.debating.formats.australs import TabbitReplySpeakerError
from tabbit.debating.formats.australs import TabbitTooManySpeechesError
from tabbit.debating.formats.australs import TabbitTotalsCannotDifferError
from tabbit.debating.formats.australs import TeamMarks
from tabbit.debating.formats.australs import TeamRanking
from tabbit.debating.formats.australs import TeamSpeakers
from tabbit.debating.formats.australs import TooManyIronPersonRounds
from tabbit.debating.judges import JudgeId
from tabbit.debating.marks import MarkRange
from tabbit.debating.marks import MarkStep
from tabbit.debating.positions import ByPosition
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import TabbitResultError
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import Preparation
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import Speech
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.standings import TeamMeasure
from tabbit.debating.standings import Unranked
from tabbit.debating.teams import Entrant


def _marks(first: int, second: int = 75, third: int = 75, reply: int = 37) -> TeamMarks:
    return TeamMarks(
        substantive=(Fraction(first), Fraction(second), Fraction(third)),
        reply=Fraction(reply),
    )


def _decision(
    ballots: Sequence[tuple[TeamMarks, TeamMarks]],
    *,
    casting_vote: JudgeId | NoCastingVote = NoCastingVote,
    affirmative: tuple[int, int, int] = (11, 12, 13),
    reply: int = 12,
    iron_person: IronPersonPermission | NotIronPerson = NotIronPerson,
) -> PanelDecision:
    """Number the judges from 1, in the order of their ballots."""
    speakers = [
        TeamSpeakers(substantive=affirmative, reply=reply, iron_person=iron_person),
        TeamSpeakers(substantive=(21, 22, 23), reply=22),
    ]
    by_judge = {
        JudgeId(number): JudgeBallot(ByPosition.in_order(Side, marks))
        for number, marks in enumerate(ballots, start=1)
    }
    return PanelDecision(
        BallotSet(
            speakers=ByPosition.in_order(Side, speakers),
            ballots=PanelBallots(frozendict(by_judge)),
        ),
        casting_vote,
    )


def _debate(
    affirmative: int,
    negative: int,
    outcome: PanelDecision | Ruling,
) -> PreliminaryDebate:
    return PreliminaryDebate(
        positions=TeamPositions.in_order(Side, [affirmative, negative]),
        marking=MarkingScale.usual(),
        outcome=outcome,
    )


def _tab(
    rounds: Sequence[Collection[PreliminaryDebate]],
    team_ranking: TeamRanking = TeamRanking.WINS,
) -> Tab:
    """Give a tournament of six teams."""
    return Tab(
        entrants=dict.fromkeys(range(1, 7), Entrant()),
        rounds=[
            PreliminaryRound(
                id=number,
                preparation=Preparation.IMPROMPTU,
                debates={DebateId(id_): debate for id_, debate in enumerate(debates)},
            )
            for number, debates in enumerate(rounds, start=1)
        ],
        regulations=Regulations(team_ranking=team_ranking),
    )


@pytest.mark.parametrize(
    ("substantive", "reply"),
    [
        pytest.param((11, 12, 11), 12, id="first and third"),
        pytest.param((11, 12, 12), 11, id="second and third"),
    ],
)
def test_two_speakers_can_give_two_speeches_each(
    substantive: tuple[int, int, int],
    reply: int,
) -> None:
    speakers = TeamSpeakers(
        substantive=substantive,
        reply=reply,
        iron_person=IronPersonPermission.GIVEN,
    )

    assert speakers.is_iron_person


@pytest.mark.parametrize(
    ("substantive", "iron_person"),
    [
        pytest.param((11, 12, 11), NotIronPerson, id="not said"),
        pytest.param((11, 12, 13), IronPersonPermission.GIVEN, id="not needed"),
    ],
)
def test_permission_is_for_a_team_with_two_speeches_by_one_speaker(
    substantive: tuple[int, int, int],
    iron_person: IronPersonPermission | NotIronPerson,
) -> None:
    """Asking for it also finds a speaker who was chosen twice by mistake."""
    with pytest.raises(TabbitIronPersonPermissionError):
        TeamSpeakers(substantive=substantive, reply=12, iron_person=iron_person)


@pytest.mark.parametrize(
    ("substantive", "reply", "error"),
    [
        pytest.param((11, 12, 13), 13, TabbitReplySpeakerError, id="third speaker"),
        pytest.param((11, 12, 13), 14, TabbitReplySpeakerError, id="did not speak"),
        pytest.param((11, 12, 11), 11, TabbitReplySpeakerError, id="also spoke third"),
        pytest.param((11, 11, 12), 11, TabbitTooManySpeechesError, id="two before"),
    ],
)
def test_reply_is_by_a_first_or_second_speaker_with_a_speech_left(
    substantive: tuple[int, int, int],
    reply: int,
    error: type[TabbitResultError],
) -> None:
    with pytest.raises(error):
        TeamSpeakers(substantive=substantive, reply=reply)


def test_only_judges_who_agreed_with_the_result_count_for_points() -> None:
    """The third judge would have brought both averages down."""
    decision = _decision(
        [
            (_marks(78), _marks(75)),
            (_marks(76), _marks(75)),
            (_marks(70), _marks(72)),
        ],
    )

    results = _debate(1, 2, decision).team_results()

    assert results == {
        1: JudgedTeamResult(has_won=True, votes=2, score=Fraction(264)),
        2: JudgedTeamResult(has_won=False, votes=1, score=Fraction(262)),
    }
    assert decision.speaker_marks(SpeechKind.SUBSTANTIVE)[11] == 77


def test_chair_decides_if_votes_are_level() -> None:
    """Only the chair's ballot then agrees with the result."""
    decision = _decision(
        [(_marks(78), _marks(75)), (_marks(75), _marks(76))],
        casting_vote=JudgeId(2),
    )

    results = _debate(1, 2, decision).team_results()

    assert results == {
        1: JudgedTeamResult(has_won=False, votes=1, score=Fraction(262)),
        2: JudgedTeamResult(has_won=True, votes=1, score=Fraction(263)),
    }


def test_better_of_two_speeches_counts_for_a_speaker() -> None:
    """The team still has the marks of both."""
    decision = _decision(
        [(_marks(72, 75, 78, reply=38), _marks(70))],
        affirmative=(11, 12, 11),
        iron_person=IronPersonPermission.GIVEN,
    )

    marks = decision.speaker_marks(SpeechKind.SUBSTANTIVE)

    assert (marks[11], marks[12]) == (78, 75)
    assert _debate(1, 2, decision).team_results()[1] == JudgedTeamResult(
        has_won=True,
        votes=1,
        score=Fraction(263),
    )


def test_every_mark_off_the_scale_is_refused() -> None:
    """Main speeches get whole marks from 70 to 80. Replies can get half marks."""
    affirmative = TeamMarks(
        substantive=(Fraction(81), Fraction("75.5"), Fraction(75)),
        reply=Fraction("37.5"),
    )
    negative = _marks(70, reply=34)

    with pytest.raises(TabbitMarksNotAllowedError) as raised:
        _debate(1, 2, _decision([(affirmative, negative)]))

    scale = MarkingScale.usual()
    assert raised.value.refused == [
        RefusedMark(
            judge_id=JudgeId(1),
            side=Side.AFFIRMATIVE,
            speech=Speech.FIRST,
            mark=Fraction(81),
            allowed=scale.substantive,
        ),
        RefusedMark(
            judge_id=JudgeId(1),
            side=Side.AFFIRMATIVE,
            speech=Speech.SECOND,
            mark=Fraction("75.5"),
            allowed=scale.substantive,
        ),
        RefusedMark(
            judge_id=JudgeId(1),
            side=Side.NEGATIVE,
            speech=Speech.REPLY,
            mark=Fraction(34),
            allowed=scale.reply,
        ),
    ]


def test_elimination_debate_needs_all_three_speakers() -> None:
    debate = EliminationDebate(
        positions=TeamPositions.in_order(Side, [1, 2]),
        marking=MarkingScale.usual(),
    )
    decision = _decision(
        [(_marks(76), _marks(75))],
        affirmative=(11, 12, 11),
        iron_person=IronPersonPermission.GIVEN,
    )

    with pytest.raises(TabbitIronPersonError):
        replace(debate, outcome=decision)


@pytest.mark.parametrize(
    ("substantive", "reply", "error"),
    [
        pytest.param((75, 75), (38, 38), TabbitTotalsCannotDifferError, id="one total"),
        pytest.param((70, 1001), (35, 40), TabbitMarkLimitError, id="too high"),
        pytest.param((-1, 80), (35, 40), TabbitMarkLimitError, id="too low"),
    ],
)
def test_marking_scale_that_cannot_be_used_is_refused(
    substantive: tuple[int, int],
    reply: tuple[int, int],
    error: type[Exception],
) -> None:
    """A judge could never vote for either team if every total were the same."""
    with pytest.raises(error):
        MarkingScale(
            substantive=MarkRange(*substantive, MarkStep.WHOLE_MARKS),
            reply=MarkRange(*reply, MarkStep.WHOLE_MARKS),
        )


def test_team_is_ruled_out_after_more_than_three_iron_person_rounds() -> None:
    """The constitution lets it debate on without breaking."""
    decision = _decision(
        [(_marks(76), _marks(75))],
        affirmative=(11, 12, 11),
        iron_person=IronPersonPermission.GIVEN,
    )
    rounds = [[_debate(1, 2, decision)]] * 4

    assert _tab(rounds[:3]).rule_out_teams() == {}
    assert _tab(rounds).rule_out_teams() == {1: TooManyIronPersonRounds()}


def test_team_is_ruled_out_after_one_iron_person_round_without_permission() -> None:
    decision = _decision(
        [(_marks(76), _marks(75))],
        affirmative=(11, 12, 11),
        iron_person=IronPersonPermission.NOT_GIVEN,
    )

    ruled_out = _tab([[_debate(1, 2, decision)]]).rule_out_teams()

    assert ruled_out == {1: IronPersonWithoutPermission()}


def test_teams_are_ranked_by_wins_and_then_points() -> None:
    """Team 1 beat team 2, and team 6 lost to a better team than team 4 did."""
    debates = [
        _debate(1, 2, _decision([(_marks(76), _marks(75))])),
        _debate(3, 4, _decision([(_marks(80), _marks(70))])),
        _debate(1, 5, _decision([(_marks(74), _marks(75))])),
        _debate(2, 6, _decision([(_marks(75), _marks(70))])),
    ]

    tab = _tab([debates[:2], debates[2:]])
    standings = tab.rank_teams(tab.entrants)

    assert [standing.team_id for standing in standings] == [1, 2, 3, 5, 6, 4]
    assert [*standings[0].record.measures.items()] == [
        (TeamMeasure.WINS, 1),
        (TeamMeasure.SPEAKER_POINTS, 524),
        (TeamMeasure.HEAD_TO_HEAD, 1),
        (TeamMeasure.OPPONENTS_SPEAKER_POINTS, 786),
        (TeamMeasure.OPPONENTS_WINS, 2),
    ]


@pytest.mark.parametrize(
    ("team_ranking", "best_first"),
    [
        pytest.param(TeamRanking.WINS, [1, 3], id="wins"),
        pytest.param(TeamRanking.WIN_RATIO, [3, 1], id="win ratio"),
    ],
)
def test_team_that_missed_rounds_is_only_behind_if_teams_are_ranked_by_wins(
    team_ranking: TeamRanking,
    best_first: list[int],
) -> None:
    """Team 1 won two of its three debates, and team 3 won the only one that it had."""
    won = _decision([(_marks(76), _marks(75))])
    rounds = [[_debate(1, 2, won)], [_debate(1, 2, won)], [_debate(3, 1, won)]]

    tab = _tab(rounds, team_ranking)
    standings = tab.rank_teams(tab.entrants)

    assert [standing.team_id for standing in standings[:2]] == best_first
    counts = {
        standing.team_id: (standing.record.points, standing.record.debate_count)
        for standing in standings
    }
    assert counts[1] == (2, 3)
    assert counts[3] == (1, 1)


def test_head_to_head_does_not_separate_three_teams() -> None:
    """Each beat one of the others, so the wins between them settle nothing."""
    won = _decision([(_marks(76), _marks(75))])

    tab = _tab([[_debate(1, 2, won)], [_debate(2, 3, won)], [_debate(3, 1, won)]])

    level = [
        (standing.rank, standing.record.measures[TeamMeasure.HEAD_TO_HEAD])
        for standing in tab.rank_teams(tab.entrants)[:3]
    ]
    assert level == [(1, 0), (1, 0), (1, 0)]


def test_head_to_head_separates_two_teams_that_are_after_the_same_place() -> None:
    """Team 1 beat team 2. Team 3 is level with them, but it cannot break."""
    won = _decision([(_marks(76), _marks(75))])
    tab = _tab([[_debate(1, 2, won)], [_debate(2, 3, won)], [_debate(3, 1, won)]])

    standings = tab.rank_teams([1, 2])

    assert [standing.team_id for standing in standings[:3]] == [1, 2, 3]


def test_speaker_who_missed_more_than_three_rounds_has_no_rank() -> None:
    """Speaker 11 has the best average, from the first of five rounds."""
    with_everyone = _debate(1, 2, _decision([(_marks(80), _marks(75))]))
    without_11 = _debate(
        1,
        2,
        _decision([(_marks(76), _marks(75))], affirmative=(14, 12, 13)),
    )
    tab = _tab([[with_everyone], *[[without_11]] * 4])

    standings = tab.rank_speakers([11, 12, 14], SpeechKind.SUBSTANTIVE)

    assert [(standing.rank, standing.speaker_id) for standing in standings] == [
        (1, 14),
        (2, 12),
        (Unranked, 11),
    ]


def test_nobody_misses_a_round_in_which_a_ruling_decided_their_debate() -> None:
    """The ballots of teams 1 and 2 were lost in four of five rounds."""
    with_ballots = _debate(1, 2, _decision([(_marks(80), _marks(75))]))
    without = _debate(1, 2, Ruling(winning_team_ids=frozenset({1}), reason="Lost."))
    tab = _tab([[with_ballots], *[[without]] * 4])

    standings = tab.rank_speakers([11, 21], SpeechKind.SUBSTANTIVE)

    assert [(standing.rank, standing.speaker_id) for standing in standings] == [
        (1, 11),
        (2, 21),
    ]


def test_speaker_whose_team_was_not_there_misses_a_round_with_a_ruling() -> None:
    """Teams 1 and 2 debated once, and stayed away from the next four rounds."""
    of_others = _debate(3, 4, Ruling(winning_team_ids=frozenset(), reason="Fire."))
    with_ballots = _debate(1, 2, _decision([(_marks(80), _marks(75))]))
    tab = _tab([[with_ballots], *[[of_others]] * 4])

    [standing] = tab.rank_speakers([11], SpeechKind.SUBSTANTIVE)

    assert standing.rank is Unranked


def test_replies_are_ranked_by_who_came_and_not_by_who_replied() -> None:
    """Speaker 11 gave one reply but was there for each round, unlike speaker 14."""
    ballots = [(_marks(76), _marks(75))]
    by_14 = _debate(1, 2, _decision(ballots, affirmative=(14, 11, 13), reply=14))
    by_11 = _debate(1, 2, _decision(ballots, reply=11))
    by_12 = _debate(1, 2, _decision(ballots, reply=12))

    tab = _tab([[by_14], [by_11], *[[by_12]] * 3])
    standings = tab.rank_speakers([11, 12, 13, 14], SpeechKind.REPLY)

    assert [(standing.rank, standing.speaker_id) for standing in standings] == [
        (1, 11),
        (1, 12),
        (Unranked, 14),
    ]
