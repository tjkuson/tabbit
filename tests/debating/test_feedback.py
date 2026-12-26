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


@pytest.mark.parametrize(
    "debate",
    [
        pytest.param(
            Debate(
                team_ids=[1, 2, 3, 4],
                roles={JudgeId(1): JudgeRole.CHAIR, JudgeId(2): JudgeRole.PANELLIST},
                round_kind=RoundKind.ELIMINATION,
                adjudication=Adjudication.OPEN,
                has_ballot=True,
            ),
            id="elimination-round",
        ),
        pytest.param(
            Debate(
                team_ids=[1, 2, 3, 4],
                roles={JudgeId(1): JudgeRole.TRAINEE},
                round_kind=RoundKind.PRELIMINARY,
                adjudication=Adjudication.OPEN,
                has_ballot=True,
            ),
            id="panel-of-one-trainee",
        ),
    ],
)
def test_no_feedback_is_owed_without_a_preliminary_adjudication(debate: Debate) -> None:
    """Nobody owes any in an elimination round. A trainee delivers no adjudication."""
    assert FeedbackExpectations.wudc().owed(debate) == []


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
    """A trainee delivers none, and nobody does in a closed round.

    Feedback is taken in an elimination round, where none is owed.
    """
    debate = Debate(
        team_ids=[1],
        roles={
            JudgeId(1): JudgeRole.CHAIR,
            JudgeId(2): JudgeRole.PANELLIST,
            JudgeId(3): JudgeRole.TRAINEE,
        },
        round_kind=RoundKind.ELIMINATION,
        adjudication=adjudication,
        has_ballot=False,
    )

    assert FeedbackExpectations.wudc().taken(debate) == taken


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
    """No two expectations from one role, on one role, or between two roles agree.

    A debate has one chair, so nothing is taken from a chair on a chair.
    """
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
    debate = Debate(
        team_ids=[1, 2, 3, 4],
        roles={JudgeId(1): giver_role, JudgeId(2): judge_role},
        round_kind=RoundKind.PRELIMINARY,
        adjudication=Adjudication.OPEN,
        has_ballot=True,
    )

    path = Path(FromJudge(JudgeId(1)), JudgeId(2))

    assert expectations.for_path(path, debate) == expectation
