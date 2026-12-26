import pytest
from hypothesis import given
from hypothesis import strategies as st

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
from tabbit.debating.judges import Speaker
from tabbit.debating.panels import AcceptedConflictWithSpeaker
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced
from tabbit.debating.proposals import JudgeAllocation
from tabbit.debating.proposals import JudgeRecord
from tabbit.debating.proposals import PassedOver
from tabbit.debating.proposals import ProposedSeat
from tabbit.debating.proposals import TabbitJudgeScoreError


def _judge(judge_id: int, *, institution_id: int | None) -> Judge:
    return Judge(
        id=JudgeId(judge_id),
        institution_id=institution_id,
        institution_conflicts={},
        speaker_conflicts={},
    )


def test_strongest_judges_get_the_most_important_debates_in_their_roles() -> None:
    """The best who can chair do, and nobody is given a role above their highest."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
            JudgeId(4): _judge(4, institution_id=None),
            JudgeId(5): _judge(5, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(7, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(3): JudgeRecord(10, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(4): JudgeRecord(8, JudgeRole.CHAIR, times_judged={}),
            JudgeId(5): JudgeRecord(10, JudgeRole.TRAINEE, times_judged={}),
        },
        debates_by_importance=[[DebateId(2)], [DebateId(1)]],
    )

    proposal = allocation.propose()

    assert proposal.to_hold_by_importance == [[DebateId(2)], [DebateId(1)]]
    assert proposal.seats == {
        JudgeId(1): ProposedSeat(
            seat=Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(2): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(3): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(4): ProposedSeat(
            seat=Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(5): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.TRAINEE),
            conflicts=[],
            judged_before={},
        ),
    }


def test_smallest_panels_are_filled_first_and_spare_judges_go_to_the_top() -> None:
    """A panel that somebody built by hand is counted, and gets nobody until level."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
            JudgeId(4): _judge(4, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(3): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={JudgeId(4): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(6, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(2): JudgeRecord(8, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(3): JudgeRecord(7, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(4): JudgeRecord(5, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)], [DebateId(3)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
        JudgeId(3): Seat(debate_id=DebateId(3), role=JudgeRole.PANELLIST),
    }


def test_panel_that_is_far_larger_gets_nobody_until_the_other_has_caught_up() -> None:
    """Every free judge goes to the debate that has none, however many that is."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
            JudgeId(4): _judge(4, institution_id=None),
            JudgeId(5): _judge(5, institution_id=None),
            JudgeId(6): _judge(6, institution_id=None),
            JudgeId(7): _judge(7, institution_id=None),
            JudgeId(8): _judge(8, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={
            JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            JudgeId(3): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            JudgeId(4): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        },
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(number): JudgeRecord(5, JudgeRole.PANELLIST, times_judged={})
            for number in range(1, 9)
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(5): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
        JudgeId(6): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
        JudgeId(7): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
        JudgeId(8): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
    }


def test_panels_are_kept_even_when_that_costs_a_conflict() -> None:
    """A debate is not left with nobody to spare a judge who is best kept from it."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=10),
            JudgeId(2): _judge(2, institution_id=11),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(
                speakers=[
                    Speaker(
                        id=1,
                        team_id=1,
                        institution_id=10,
                        institution_conflicts={},
                    ),
                    Speaker(
                        id=2,
                        team_id=2,
                        institution_id=11,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(8, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(2): JudgeRecord(6, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
    }


def test_judge_who_is_on_a_debate_or_not_available_is_not_proposed() -> None:
    """Only the judge who is free is given a seat, and nobody else is moved."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[JudgeId(2)],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={JudgeId(1): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST)},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(10, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(3): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {JudgeId(3): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)}
    assert proposal.left_out == []


def test_debate_that_has_been_held_gets_nobody() -> None:
    """Its panel records who judged it, so the free judge goes to the other debate."""
    panels = Panels(
        judges={JudgeId(1): _judge(1, institution_id=None)},
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=True),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={JudgeId(1): JudgeRecord(8, JudgeRole.CHAIR, times_judged={})},
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert proposal.to_hold_by_importance == [[DebateId(2)]]
    assert seats == {JudgeId(1): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR)}


def test_debate_that_has_been_held_does_not_change_who_chairs_the_others() -> None:
    """Debates are ranked for importance among those still to be held."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=1),
            JudgeId(3): _judge(3, institution_id=2),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(
                speakers=[
                    Speaker(
                        id=1,
                        team_id=1,
                        institution_id=2,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=True),
            DebateId(3): JudgedDebate(
                speakers=[
                    Speaker(
                        id=2,
                        team_id=2,
                        institution_id=1,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(7, JudgeRole.CHAIR, times_judged={}),
            JudgeId(3): JudgeRecord(4, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)], [DebateId(3)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(3), role=JudgeRole.CHAIR),
        JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
        JudgeId(3): Seat(debate_id=DebateId(3), role=JudgeRole.PANELLIST),
    }


def test_debate_keeps_the_chair_that_it_has() -> None:
    """A stronger judge who is free joins the debate as a panellist."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[], has_ballot=False)},
        seats={JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(10, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)}
    assert proposal.passed_over == []


def test_judge_is_not_proposed_where_they_can_never_sit() -> None:
    """The debate goes without a chair, and says whose conflict left it so."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={JudgeId(1): _judge(1, institution_id=10)},
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False)},
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={JudgeId(1): JudgeRecord(8, JudgeRole.CHAIR, times_judged={})},
        debates_by_importance=[[DebateId(1)]],
    )

    proposal = allocation.propose()

    assert proposal.seats == {}
    assert proposal.left_out == [JudgeId(1)]
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(1),
            conflicts=[
                ConflictWithSpeaker(
                    judge_id=JudgeId(1),
                    speaker=speaker,
                    reason=SameInstitution(institution_id=10),
                    level=ConflictLevel.NEVER,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
    ]


def test_weaker_judge_is_proposed_to_spare_a_conflict_that_is_best_avoided() -> None:
    """The debate says which stronger judge was passed over for its chair, and why."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=10),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    assert proposal.seats == {
        JudgeId(1): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(2): ProposedSeat(
            seat=Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={},
        ),
    }
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(1),
            conflicts=[
                ConflictWithSpeaker(
                    judge_id=JudgeId(1),
                    speaker=speaker,
                    reason=SameInstitution(institution_id=10),
                    level=ConflictLevel.AVOID,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
    ]


def test_stronger_judge_chairs_the_debate_that_the_weaker_one_can_never_chair() -> None:
    """The more important debate says whose conflict left it with the weaker chair."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=10),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[speaker], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
        JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
    }
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(1),
            conflicts=[],
            chair_conflicts_if_swapped=[
                ConflictWithSpeaker(
                    judge_id=JudgeId(2),
                    speaker=speaker,
                    reason=SameInstitution(institution_id=10),
                    level=ConflictLevel.NEVER,
                ),
            ],
        ),
    ]


def test_judge_who_chairs_a_more_important_debate_is_not_passed_over() -> None:
    """Their conflict with a lesser debate is not why its chair is weaker."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=10),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[speaker], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    assert proposal.passed_over == []


def test_conflict_is_accepted_if_the_debate_would_go_without_a_judge() -> None:
    """The move that seats the judge accepts the conflict as it is."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={JudgeId(1): _judge(1, institution_id=10)},
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False)},
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={JudgeId(1): JudgeRecord(8, JudgeRole.CHAIR, times_judged={})},
        debates_by_importance=[[DebateId(1)]],
    )

    proposal = allocation.propose()

    assert proposal.moves() == {
        JudgeId(1): Move(
            origin=Unplaced(),
            destination=Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            accepting=frozenset(
                {
                    AcceptedConflictWithSpeaker(
                        speaker_id=1,
                        reason=SameInstitution(institution_id=10),
                        level=ConflictLevel.AVOID,
                    ),
                },
            ),
        ),
    }


def test_judge_is_kept_off_a_debate_with_a_judge_they_can_never_sit_with() -> None:
    """A conflict with a judge who is on the debate counts as one with a team does."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={
            frozenset({JudgeId(1), JudgeId(2)}): {
                JudgeJudgeConflict(kind_id=1): ConflictLevel.NEVER,
            },
        },
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(8, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(2): JudgeRecord(8, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR)}
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(2),
            conflicts=[
                ConflictWithJudge(
                    judge_id=JudgeId(2),
                    other_judge_id=JudgeId(1),
                    reason=JudgeJudgeConflict(kind_id=1),
                    level=ConflictLevel.NEVER,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
    ]


def test_trainees_are_spread_apart_from_the_judges_who_have_a_vote() -> None:
    """A trainee does not fill a panel, and a debate's trainees are counted alone."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.TRAINEE)},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(3, JudgeRole.TRAINEE, times_judged={}),
            JudgeId(2): JudgeRecord(7, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(3): JudgeRecord(3, JudgeRole.TRAINEE, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        JudgeId(3): Seat(debate_id=DebateId(2), role=JudgeRole.TRAINEE),
    }


def test_judges_go_on_to_other_debates_when_none_can_join_the_smallest_panel() -> None:
    """A debate that nobody can join does not stop the rest from getting judges."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=10),
            JudgeId(2): _judge(2, institution_id=10),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.IGNORE,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(8, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(2): JudgeRecord(7, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
        JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
    }


def test_judge_who_has_not_judged_a_team_is_preferred_to_one_as_strong_who_has() -> (
    None
):
    """Judging a team again only decides between judges with the same score."""
    first = Speaker(id=1, team_id=1, institution_id=None, institution_conflicts={})
    second = Speaker(id=2, team_id=2, institution_id=None, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[first], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[second], has_ballot=False),
            DebateId(3): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={1: 1}),
            JudgeId(2): JudgeRecord(7, JudgeRole.CHAIR, times_judged={2: 1}),
            JudgeId(3): JudgeRecord(7, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)], [DebateId(3)]],
    )

    proposal = allocation.propose()

    assert proposal.seats == {
        JudgeId(1): ProposedSeat(
            seat=Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={1: 1},
        ),
        JudgeId(2): ProposedSeat(
            seat=Seat(debate_id=DebateId(3), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(3): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
            conflicts=[],
            judged_before={},
        ),
    }


def test_stronger_judge_joins_the_weaker_panel_of_debates_that_are_level() -> None:
    """Neither debate is owed the better judge, so their panels come out even."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
            JudgeId(4): _judge(4, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={
            JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
        },
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(3): JudgeRecord(8, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(4): JudgeRecord(5, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1), DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert proposal.to_hold_by_importance == [[DebateId(1), DebateId(2)]]
    assert seats == {
        JudgeId(3): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        JudgeId(4): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
    }


def test_judge_who_chairs_a_debate_that_is_level_is_not_passed_over() -> None:
    """A debate is not owed a stronger chair than one that is as important."""
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=10),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[speaker], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(6, JudgeRole.CHAIR, times_judged={}),
        },
        debates_by_importance=[[DebateId(1), DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
        JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
    }
    assert proposal.passed_over == []


def test_judge_is_kept_from_a_team_more_the_more_often_they_have_judged_them() -> None:
    """Two judges see a team for a second time, to spare one of them a fourth."""
    first = Speaker(id=1, team_id=1, institution_id=None, institution_conflicts={})
    second = Speaker(id=2, team_id=2, institution_id=None, institution_conflicts={})
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[first], has_ballot=False),
            DebateId(2): JudgedDebate(speakers=[second], has_ballot=False),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(7, JudgeRole.CHAIR, times_judged={1: 3, 2: 1}),
            JudgeId(2): JudgeRecord(7, JudgeRole.CHAIR, times_judged={1: 1}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(1): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
        JudgeId(2): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
    }


def test_judge_is_kept_off_a_debate_with_a_proposed_judge_they_can_never_sit_with() -> (
    None
):
    """The judges proposed for a debate count as the judges who are on it do."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={
            frozenset({JudgeId(1), JudgeId(2)}): {
                JudgeJudgeConflict(kind_id=1): ConflictLevel.NEVER,
            },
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
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(2): JudgeRecord(7, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)}
    assert proposal.left_out == [JudgeId(2)]


def test_judge_is_not_given_a_seat_that_would_leave_another_with_a_conflict() -> None:
    """A plan counts the conflicts of every judge, not only of the one being seated."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
            JudgeId(4): _judge(4, institution_id=None),
            JudgeId(5): _judge(5, institution_id=1),
            JudgeId(6): _judge(6, institution_id=2),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(speakers=[], has_ballot=False),
            DebateId(2): JudgedDebate(
                speakers=[
                    Speaker(
                        id=1,
                        team_id=1,
                        institution_id=1,
                        institution_conflicts={},
                    ),
                    Speaker(
                        id=2,
                        team_id=2,
                        institution_id=2,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
        },
        seats={
            JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
        },
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(8, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(8, JudgeRole.CHAIR, times_judged={}),
            JudgeId(3): JudgeRecord(7, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(4): JudgeRecord(6, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(5): JudgeRecord(5, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(6): JudgeRecord(4, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1), DebateId(2)]],
    )

    proposal = allocation.propose()

    assert proposal.seats == {
        JudgeId(3): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(4): ProposedSeat(
            seat=Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(5): ProposedSeat(
            seat=Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            conflicts=[],
            judged_before={},
        ),
        JudgeId(6): ProposedSeat(
            seat=Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
            conflicts=[],
            judged_before={},
        ),
    }


def test_conflicts_with_two_speakers_of_one_team_count_once() -> None:
    """A team counts once, however many of its speakers a judge has a conflict with."""
    panels = Panels(
        judges={JudgeId(1): _judge(1, institution_id=10)},
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(
                speakers=[
                    Speaker(
                        id=1,
                        team_id=1,
                        institution_id=10,
                        institution_conflicts={},
                    ),
                    Speaker(
                        id=2,
                        team_id=1,
                        institution_id=10,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
            DebateId(2): JudgedDebate(
                speakers=[
                    Speaker(
                        id=3,
                        team_id=2,
                        institution_id=10,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
        },
        seats={},
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.AVOID,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={JudgeId(1): JudgeRecord(8, JudgeRole.CHAIR, times_judged={})},
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)}


def test_larger_panel_goes_to_the_more_important_debate() -> None:
    """The spare seat is on the top debate, though one judge can never sit there."""
    panels = Panels(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
            JudgeId(3): _judge(3, institution_id=None),
            JudgeId(4): _judge(4, institution_id=None),
            JudgeId(5): _judge(5, institution_id=10),
        },
        recorded_between_judges={},
        unavailable=[],
        with_feedback=[],
        debates={
            DebateId(1): JudgedDebate(
                speakers=[
                    Speaker(
                        id=1,
                        team_id=1,
                        institution_id=10,
                        institution_conflicts={},
                    ),
                ],
                has_ballot=False,
            ),
            DebateId(2): JudgedDebate(speakers=[], has_ballot=False),
        },
        seats={
            JudgeId(1): Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR),
            JudgeId(2): Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR),
        },
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(1): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(2): JudgeRecord(9, JudgeRole.CHAIR, times_judged={}),
            JudgeId(3): JudgeRecord(8, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(4): JudgeRecord(7, JudgeRole.PANELLIST, times_judged={}),
            JudgeId(5): JudgeRecord(1, JudgeRole.PANELLIST, times_judged={}),
        },
        debates_by_importance=[[DebateId(1)], [DebateId(2)]],
    )

    proposal = allocation.propose()

    seats = {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}
    assert seats == {
        JudgeId(3): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        JudgeId(4): Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST),
        JudgeId(5): Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST),
    }


def test_judge_needs_a_score_above_zero() -> None:
    """The reasons given for a weaker chair only hold if every score counts."""
    with pytest.raises(TabbitJudgeScoreError):
        JudgeRecord(0, JudgeRole.CHAIR, times_judged={})


@st.composite
def allocations(draw: st.DrawFn) -> JudgeAllocation:
    """Draw a round of up to six judges and three debates, with conflicts.

    Each debate has one speaker. A judge or a speaker may be from one of two
    institutions, and the first two judges may have a recorded conflict. Some judges
    are on a debate already, which has one chair at most.
    """
    judge_ids = [JudgeId(number) for number in range(1, draw(st.integers(1, 6)) + 1)]
    debate_ids = [DebateId(number) for number in range(1, draw(st.integers(1, 3)) + 1)]
    institution_ids = st.sampled_from([None, 10, 11])
    panellists = draw(
        st.dictionaries(
            st.sampled_from(judge_ids),
            st.builds(
                Seat,
                debate_id=st.sampled_from(debate_ids),
                role=st.just(JudgeRole.PANELLIST),
            ),
        ),
    )
    chair_of = draw(
        st.dictionaries(st.sampled_from(debate_ids), st.sampled_from(judge_ids)),
    )
    chairs = {
        judge_id: Seat(debate_id=debate_id, role=JudgeRole.CHAIR)
        for debate_id, judge_id in chair_of.items()
    }
    panels = Panels(
        judges={
            judge_id: _judge(judge_id, institution_id=draw(institution_ids))
            for judge_id in judge_ids
        },
        recorded_between_judges=draw(
            st.dictionaries(
                st.just(frozenset({JudgeId(1), JudgeId(2)})),
                st.fixed_dictionaries(
                    {JudgeJudgeConflict(kind_id=1): st.sampled_from(ConflictLevel)},
                ),
            ),
        ),
        unavailable=draw(st.sets(st.sampled_from(judge_ids))),
        with_feedback=[],
        debates={
            debate_id: JudgedDebate(
                speakers=[
                    Speaker(
                        id=debate_id,
                        team_id=debate_id,
                        institution_id=draw(institution_ids),
                        institution_conflicts={},
                    ),
                ],
                has_ballot=draw(st.booleans()),
            )
            for debate_id in debate_ids
        },
        seats=panellists | chairs,
        accepted_with_speakers={},
        accepted_between_judges={},
        same_institution_rule=draw(st.sampled_from(SameInstitutionRule)),
        panel_institution_rule=draw(st.sampled_from(PanelInstitutionRule)),
    )
    records = {
        judge_id: JudgeRecord(
            score=draw(st.integers(1, 3)),
            highest_role=draw(st.sampled_from(JudgeRole)),
            times_judged={},
        )
        for judge_id in judge_ids
    }
    level_of = {debate_id: draw(st.integers(1, 3)) for debate_id in debate_ids}
    return JudgeAllocation(
        panels=panels,
        records=records,
        debates_by_importance=[
            [debate_id for debate_id in debate_ids if level_of[debate_id] == level]
            for level in sorted(set(level_of.values()))
        ],
    )


@given(allocation=allocations())
def test_proposed_moves_pass_the_checks_that_moves_by_hand_do(
    allocation: JudgeAllocation,
) -> None:
    """Whatever the round, they can be made as they are, with no "never" conflict."""
    proposal = allocation.propose()

    allocation.panels.check_moves(proposal.moves())
    levels = {
        conflict.level
        for proposed in proposal.seats.values()
        for conflict in proposed.conflicts
    }
    assert ConflictLevel.NEVER not in levels
