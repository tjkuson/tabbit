import pytest

from tabbit.debating.feedback import Debate
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import RoundKind


def test_feedback_in_an_elimination_round_is_taken_but_not_owed() -> None:
    debate = Debate(
        team_ids=[1],
        roles={JudgeId(1): JudgeRole.CHAIR},
        judged_by=[JudgeId(1)],
        round_kind=RoundKind.ELIMINATION,
        adjudication=Adjudication.OPEN,
        is_decided=True,
    )
    expectations = FeedbackExpectations.wudc()

    assert expectations.taken(debate) == [Path(FromTeam(1), JudgeId(1))]
    assert expectations.owed(debate) == []


@pytest.mark.parametrize(
    ("adjudication", "taken"),
    [
        pytest.param(
            Adjudication.OPEN,
            [
                Path(FromTeam(1), JudgeId(1)),
                Path(FromTeam(1), JudgeId(2)),
                Path(FromJudge(JudgeId(1)), JudgeId(2)),
                Path(FromJudge(JudgeId(1)), JudgeId(3)),
                Path(FromJudge(JudgeId(2)), JudgeId(1)),
                Path(FromJudge(JudgeId(3)), JudgeId(1)),
            ],
            id="open-round",
        ),
        pytest.param(
            Adjudication.CLOSED,
            [
                Path(FromJudge(JudgeId(1)), JudgeId(2)),
                Path(FromJudge(JudgeId(1)), JudgeId(3)),
                Path(FromJudge(JudgeId(2)), JudgeId(1)),
                Path(FromJudge(JudgeId(3)), JudgeId(1)),
            ],
            id="closed-round",
        ),
    ],
)
def test_team_gives_feedback_on_a_judge_who_delivered_the_adjudication(
    adjudication: Adjudication,
    taken: list[Path],
) -> None:
    """A trainee delivers none, and nobody does in a closed round."""
    debate = Debate(
        team_ids=[1],
        roles={
            JudgeId(1): JudgeRole.CHAIR,
            JudgeId(2): JudgeRole.PANELLIST,
            JudgeId(3): JudgeRole.TRAINEE,
        },
        judged_by=[JudgeId(1), JudgeId(2), JudgeId(3)],
        round_kind=RoundKind.PRELIMINARY,
        adjudication=adjudication,
        is_decided=True,
    )

    assert FeedbackExpectations.wudc().taken(debate) == taken


def test_judge_who_left_before_the_end_has_no_part_in_feedback() -> None:
    """Judge 2 did not hear the whole debate, or join in deciding it."""
    debate = Debate(
        team_ids=[1],
        roles={
            JudgeId(1): JudgeRole.CHAIR,
            JudgeId(2): JudgeRole.PANELLIST,
            JudgeId(3): JudgeRole.PANELLIST,
        },
        judged_by=[JudgeId(1), JudgeId(3)],
        round_kind=RoundKind.PRELIMINARY,
        adjudication=Adjudication.OPEN,
        is_decided=True,
    )

    assert FeedbackExpectations.wudc().taken(debate) == [
        Path(FromTeam(1), JudgeId(1)),
        Path(FromTeam(1), JudgeId(3)),
        Path(FromJudge(JudgeId(1)), JudgeId(3)),
        Path(FromJudge(JudgeId(3)), JudgeId(1)),
    ]


@pytest.mark.parametrize(
    ("giver_role", "judge_role", "expectation"),
    [
        pytest.param(
            JudgeRole.CHAIR,
            JudgeRole.CHAIR,
            Expectation.NOT_TAKEN,
            id="chair-on-chair",
        ),
        pytest.param(
            JudgeRole.CHAIR,
            JudgeRole.PANELLIST,
            Expectation.EXPECTED,
            id="chair-on-panellist",
        ),
        pytest.param(
            JudgeRole.CHAIR,
            JudgeRole.TRAINEE,
            Expectation.ACCEPTED,
            id="chair-on-trainee",
        ),
        pytest.param(
            JudgeRole.PANELLIST,
            JudgeRole.CHAIR,
            Expectation.ACCEPTED,
            id="panellist-on-chair",
        ),
        pytest.param(
            JudgeRole.PANELLIST,
            JudgeRole.PANELLIST,
            Expectation.NOT_TAKEN,
            id="panellist-on-panellist",
        ),
        pytest.param(
            JudgeRole.PANELLIST,
            JudgeRole.TRAINEE,
            Expectation.EXPECTED,
            id="panellist-on-trainee",
        ),
        pytest.param(
            JudgeRole.TRAINEE,
            JudgeRole.CHAIR,
            Expectation.EXPECTED,
            id="trainee-on-chair",
        ),
        pytest.param(
            JudgeRole.TRAINEE,
            JudgeRole.PANELLIST,
            Expectation.ACCEPTED,
            id="trainee-on-panellist",
        ),
        pytest.param(
            JudgeRole.TRAINEE,
            JudgeRole.TRAINEE,
            Expectation.NOT_TAKEN,
            id="trainee-on-trainee",
        ),
    ],
)
def test_feedback_between_judges_follows_the_expectation_for_their_roles(
    giver_role: JudgeRole,
    judge_role: JudgeRole,
    expectation: Expectation,
) -> None:
    """A debate has one chair, so nothing is taken from a chair on a chair."""
    expectations = FeedbackExpectations(
        from_teams=Expectation.NOT_TAKEN,
        chair_on_panellist=Expectation.EXPECTED,
        chair_on_trainee=Expectation.ACCEPTED,
        panellist_on_chair=Expectation.ACCEPTED,
        panellist_on_panellist=Expectation.NOT_TAKEN,
        panellist_on_trainee=Expectation.EXPECTED,
        trainee_on_chair=Expectation.EXPECTED,
        trainee_on_panellist=Expectation.ACCEPTED,
        trainee_on_trainee=Expectation.NOT_TAKEN,
    )

    assert expectations.judge_on_judge(giver_role, judge_role) == expectation
