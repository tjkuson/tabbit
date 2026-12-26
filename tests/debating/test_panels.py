import pytest

from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitution
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import SharedInstitution
from tabbit.debating.judges import Speaker
from tabbit.debating.panels import AcceptedConflictWithJudge
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.panels import TabbitConflictsNotAcceptedError
from tabbit.debating.panels import Unplaced


def _judge(judge_id: int, *, institution_id: int | None) -> Judge:
    return Judge(
        id=JudgeId(judge_id),
        institution_id=institution_id,
        institution_conflicts={},
        speaker_conflicts={},
    )


def test_conflict_that_has_eased_since_it_was_accepted_is_still_accepted() -> None:
    """Only a conflict that has got worse is asked about again."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    seat = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    same_institution = SameInstitution(institution_id=10)
    panels = Panels(
        judges={JudgeId(1): _judge(1, institution_id=10)},
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False)},
        seats={JudgeId(1): seat},
        accepted_with_speakers={(JudgeId(1), 1, same_institution): ConflictLevel.NEVER},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )

    [conflict] = panels.conflicts_in(JudgeId(1), panels.seats)

    assert conflict.level == ConflictLevel.AVOID
    assert panels.is_accepted(conflict)


def test_judge_who_changes_debate_has_to_accept_their_conflicts_there() -> None:
    """Being on one debate does not let a judge join another without being asked."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    first = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    second = Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR)
    panels = Panels(
        judges={JudgeId(1): _judge(1, institution_id=10)},
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[speaker], has_ballot=False),
        },
        seats={JudgeId(1): first},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    move = Move(origin=first, destination=second, accepting=frozenset())

    with pytest.raises(TabbitConflictsNotAcceptedError) as refusal:
        panels.check_moves({JudgeId(1): move})

    assert refusal.value.conflicts == [
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=SameInstitution(institution_id=10),
            level=ConflictLevel.NEVER,
        ),
    ]


def test_judge_who_joins_a_debate_has_to_accept_a_conflict_with_a_judge_on_it() -> None:
    """The judge who is already there is not asked."""
    chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    recorded = JudgeJudgeConflict(kind_id=1)
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={
            frozenset({JudgeId(1), JudgeId(2)}): {recorded: ConflictLevel.NEVER},
        },
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={JudgeId(2): chair},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    accepted = AcceptedConflictWithJudge(
        other_judge_id=JudgeId(2),
        reason=recorded,
        level=ConflictLevel.NEVER,
    )
    without = Move(origin=Unplaced(), destination=panellist, accepting=frozenset())
    accepting = Move(
        origin=Unplaced(),
        destination=panellist,
        accepting=frozenset({accepted}),
    )

    with pytest.raises(TabbitConflictsNotAcceptedError) as refusal:
        panels.check_moves({JudgeId(1): without})
    panels.check_moves({JudgeId(1): accepting})

    assert refusal.value.conflicts == [
        ConflictWithJudge(
            judge_id=JudgeId(1),
            other_judge_id=JudgeId(2),
            reason=recorded,
            level=ConflictLevel.NEVER,
        ),
    ]


def test_judge_has_no_conflict_with_a_judge_who_leaves_as_they_join() -> None:
    """Conflicts are worked out from where the judges would be after every move."""
    first = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    second = Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR)
    recorded = JudgeJudgeConflict(kind_id=1)
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={
            frozenset({JudgeId(1), JudgeId(2)}): {recorded: ConflictLevel.NEVER},
        },
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={JudgeId(2): first},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    moves = {
        JudgeId(1): Move(origin=Unplaced(), destination=first, accepting=frozenset()),
        JudgeId(2): Move(origin=first, destination=second, accepting=frozenset()),
    }

    panels.check_moves(moves)

    assert panels.seats_after(moves) == {JudgeId(1): first, JudgeId(2): second}


def test_judges_who_join_a_debate_together_each_accept_their_conflict() -> None:
    """Each move accepts what its own judge has, so one acceptance is not enough."""
    chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    recorded = JudgeJudgeConflict(kind_id=1)
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={
            frozenset({JudgeId(1), JudgeId(2)}): {recorded: ConflictLevel.NEVER},
        },
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    accepted = AcceptedConflictWithJudge(
        other_judge_id=JudgeId(2),
        reason=recorded,
        level=ConflictLevel.NEVER,
    )
    moves = {
        JudgeId(1): Move(
            origin=Unplaced(),
            destination=chair,
            accepting=frozenset({accepted}),
        ),
        JudgeId(2): Move(
            origin=Unplaced(),
            destination=panellist,
            accepting=frozenset(),
        ),
    }

    with pytest.raises(TabbitConflictsNotAcceptedError) as refusal:
        panels.check_moves(moves)

    assert refusal.value.conflicts == [
        ConflictWithJudge(
            judge_id=JudgeId(1),
            other_judge_id=JudgeId(2),
            reason=recorded,
            level=ConflictLevel.NEVER,
        ),
        ConflictWithJudge(
            judge_id=JudgeId(2),
            other_judge_id=JudgeId(1),
            reason=recorded,
            level=ConflictLevel.NEVER,
        ),
    ]


def test_conflict_between_judges_that_has_got_worse_is_no_longer_accepted() -> None:
    """What was accepted is the conflict as it was, so it is asked about again."""
    chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    judge_ids = frozenset({JudgeId(1), JudgeId(2)})
    recorded = JudgeJudgeConflict(kind_id=1)
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={judge_ids: {recorded: ConflictLevel.NEVER}},
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={JudgeId(1): chair, JudgeId(2): panellist},
        accepted_with_speakers={},
        accepted_between_judges={(judge_ids, recorded): ConflictLevel.AVOID},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )

    [conflict] = panels.conflicts_in(JudgeId(1), panels.seats)

    assert conflict.level == ConflictLevel.NEVER
    assert not panels.is_accepted(conflict)


def test_sharing_an_institution_is_accepted_with_one_judge_at_a_time() -> None:
    """A third judge who shares it is a conflict that has not been accepted."""
    shared = SharedInstitution(institution_id=10)
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=10),
            JudgeId(2): _judge(2, institution_id=10),
            JudgeId(3): _judge(3, institution_id=10),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={
            JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            JudgeId(3): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        },
        accepted_with_speakers={},
        accepted_between_judges={
            (frozenset({JudgeId(1), JudgeId(2)}), shared): ConflictLevel.AVOID,
        },
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )

    with_second, with_third = panels.conflicts_in(JudgeId(1), panels.seats)

    assert panels.is_accepted(with_second)
    assert not panels.is_accepted(with_third)


def test_unavailable_chair_can_step_down_in_their_debate() -> None:
    """A chair who does not turn up hands over to a panellist in one request."""
    chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[JudgeId(1)],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={JudgeId(1): chair, JudgeId(2): panellist},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    moves = {
        JudgeId(1): Move(origin=chair, destination=panellist, accepting=frozenset()),
        JudgeId(2): Move(origin=panellist, destination=chair, accepting=frozenset()),
    }

    panels.check_moves(moves)

    assert panels.seats_after(moves) == {JudgeId(1): panellist, JudgeId(2): chair}
