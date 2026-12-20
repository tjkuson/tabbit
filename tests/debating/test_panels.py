import pytest

from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import SameInstitution
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import Speaker
from tabbit.debating.panels import AcceptedConflict
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.panels import TabbitConflictsNotAcceptedError


def test_conflict_that_has_eased_since_it_was_accepted_is_still_accepted() -> None:
    """Only a conflict that has got worse is asked about again."""
    speaker = Speaker(id=1, team_id=1, institution_id=10)
    seat = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    accepted_at_never = AcceptedConflict(
        speaker_id=1,
        reason=SameInstitution(institution_id=10),
        level=ConflictLevel.NEVER,
    )
    panels = Panels(
        judges={
            JudgeId(1): Judge(id=JudgeId(1), institution_id=10, recorded_conflicts={}),
        },
        unavailable=[],
        debates={DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False)},
        seats={JudgeId(1): seat},
        accepted={JudgeId(1): [accepted_at_never]},
        same_institution_rule=SameInstitutionRule.AVOID,
    )

    [conflict] = panels.conflicts_in(JudgeId(1), seat)

    assert conflict.level == ConflictLevel.AVOID
    assert panels.is_accepted(conflict)


def test_judge_who_changes_debate_has_to_accept_their_conflicts_there() -> None:
    """Being on one debate does not let a judge join another without being asked."""
    speaker = Speaker(id=1, team_id=1, institution_id=10)
    first = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    second = Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR)
    panels = Panels(
        judges={
            JudgeId(1): Judge(id=JudgeId(1), institution_id=10, recorded_conflicts={}),
        },
        unavailable=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[speaker], has_ballot=False),
        },
        seats={JudgeId(1): first},
        accepted={},
        same_institution_rule=SameInstitutionRule.NEVER,
    )
    move = Move(origin=first, destination=second, accepting=[])

    with pytest.raises(TabbitConflictsNotAcceptedError) as refusal:
        panels.check_moves({JudgeId(1): move})

    assert [conflict.speaker for conflict in refusal.value.conflicts] == [speaker]


def test_unavailable_chair_can_step_down_in_their_debate() -> None:
    """A chair who does not turn up hands over to a panellist in one request."""
    chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    panels = Panels(
        judges={
            JudgeId(1): Judge(
                id=JudgeId(1),
                institution_id=None,
                recorded_conflicts={},
            ),
            JudgeId(2): Judge(
                id=JudgeId(2),
                institution_id=None,
                recorded_conflicts={},
            ),
        },
        unavailable=[JudgeId(1)],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={JudgeId(1): chair, JudgeId(2): panellist},
        accepted={},
        same_institution_rule=SameInstitutionRule.NEVER,
    )
    moves = {
        JudgeId(1): Move(origin=chair, destination=panellist, accepting=[]),
        JudgeId(2): Move(origin=panellist, destination=chair, accepting=[]),
    }

    panels.check_moves(moves)

    assert panels.seats_after(moves) == {JudgeId(1): panellist, JudgeId(2): chair}
