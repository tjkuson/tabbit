from collections.abc import Collection
from collections.abc import Mapping

import pytest

from tabbit.debating.debates import DebateId
from tabbit.debating.judges import AcceptedConflictWithJudge
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import JudgePool
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.panels import Acceptances
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.panels import TabbitConflictsNotAcceptedError
from tabbit.debating.panels import Unplaced
from tabbit.debating.rounds import DebateStatus


def _panels(
    seats: Mapping[int, Seat],
    *,
    conflicts: Mapping[tuple[int, int], ConflictLevel] = frozendict(),
    accepted: Mapping[tuple[int, int], ConflictLevel] = frozendict(),
    unavailable: Collection[int] = (),
) -> Panels:
    """Give three judges and two debates, with conflicts of kind 1 between judges."""
    recorded = JudgeJudgeConflict(kind_id=1)
    return Panels(
        pool=JudgePool(
            judges={
                JudgeId(judge_id): Judge(
                    id=JudgeId(judge_id),
                    institution_id=None,
                    institution_conflicts={},
                    speaker_conflicts={},
                )
                for judge_id in (1, 2, 3)
            },
            recorded_between_judges={
                frozenset({JudgeId(first_id), JudgeId(second_id)}): {recorded: level}
                for (first_id, second_id), level in conflicts.items()
            },
            same_institution_rule=SameInstitutionRule.IGNORE,
            panel_institution_rule=PanelInstitutionRule.IGNORE,
        ),
        unavailable=[JudgeId(judge_id) for judge_id in unavailable],
        debates={
            DebateId(debate_id): JudgedDebate(
                team_ids=[],
                speakers=[],
                status=DebateStatus.TO_BE_HELD,
                panel={},
            )
            for debate_id in (1, 2)
        },
        seats={JudgeId(judge_id): seat for judge_id, seat in seats.items()},
        acceptances=Acceptances(
            with_speakers={},
            between_judges={
                (frozenset({JudgeId(first_id), JudgeId(second_id)}), recorded): level
                for (first_id, second_id), level in accepted.items()
            },
        ),
        with_feedback=[],
    )


@pytest.mark.parametrize(
    ("accepted_at", "level", "is_accepted"),
    [
        pytest.param(ConflictLevel.NEVER, ConflictLevel.AVOID, True, id="eased"),
        pytest.param(ConflictLevel.AVOID, ConflictLevel.NEVER, False, id="worse"),
    ],
)
def test_accepted_conflict_is_asked_about_again_only_if_it_gets_worse(
    accepted_at: ConflictLevel,
    level: ConflictLevel,
    is_accepted: bool,
) -> None:
    panels = _panels(
        {
            1: Seat(DebateId(1), JudgeRole.CHAIR),
            2: Seat(DebateId(1), JudgeRole.PANELLIST),
        },
        conflicts={(1, 2): level},
        accepted={(1, 2): accepted_at},
    )

    [conflict] = panels.conflicts_in(JudgeId(1), panels.seats)

    assert panels.acceptances.cover(conflict) == is_accepted


def test_conflict_is_accepted_with_one_judge_at_a_time() -> None:
    """A conflict of the same kind with a third judge has not been accepted."""
    panels = _panels(
        {
            1: Seat(DebateId(1), JudgeRole.CHAIR),
            2: Seat(DebateId(1), JudgeRole.PANELLIST),
            3: Seat(DebateId(1), JudgeRole.PANELLIST),
        },
        conflicts={(1, 2): ConflictLevel.AVOID, (1, 3): ConflictLevel.AVOID},
        accepted={(1, 2): ConflictLevel.AVOID},
    )

    with_second, with_third = panels.conflicts_in(JudgeId(1), panels.seats)

    assert panels.acceptances.cover(with_second)
    assert not panels.acceptances.cover(with_third)


def test_judge_who_changes_debate_has_to_accept_their_conflicts_there() -> None:
    """The judge who is there already is not asked."""
    panellist = Seat(DebateId(1), JudgeRole.PANELLIST)
    elsewhere = Seat(DebateId(2), JudgeRole.PANELLIST)
    panels = _panels(
        {1: elsewhere, 2: Seat(DebateId(1), JudgeRole.CHAIR)},
        conflicts={(1, 2): ConflictLevel.NEVER},
    )
    accepted = AcceptedConflictWithJudge(
        other_judge_id=JudgeId(2),
        reason=JudgeJudgeConflict(kind_id=1),
        level=ConflictLevel.NEVER,
    )
    without = Move(elsewhere, panellist, accepting=frozenset())
    accepting = Move(elsewhere, panellist, accepting=frozenset({accepted}))

    with pytest.raises(TabbitConflictsNotAcceptedError) as refusal:
        panels.check_moves({JudgeId(1): without})
    panels.check_moves({JudgeId(1): accepting})

    assert refusal.value.conflicts == [
        ConflictWithJudge(
            judge_id=JudgeId(1),
            other_judge_id=JudgeId(2),
            reason=JudgeJudgeConflict(kind_id=1),
            level=ConflictLevel.NEVER,
        ),
    ]


def test_judges_who_join_a_debate_together_each_accept_their_conflict() -> None:
    """Each move accepts what its own judge has, so one acceptance is not enough."""
    chair = Seat(DebateId(1), JudgeRole.CHAIR)
    panellist = Seat(DebateId(1), JudgeRole.PANELLIST)
    panels = _panels({}, conflicts={(1, 2): ConflictLevel.NEVER})
    accepted = AcceptedConflictWithJudge(
        other_judge_id=JudgeId(2),
        reason=JudgeJudgeConflict(kind_id=1),
        level=ConflictLevel.NEVER,
    )
    moves = {
        JudgeId(1): Move(Unplaced(), chair, accepting=frozenset({accepted})),
        JudgeId(2): Move(Unplaced(), panellist, accepting=frozenset()),
    }

    with pytest.raises(TabbitConflictsNotAcceptedError) as refusal:
        panels.check_moves(moves)

    assert refusal.value.conflicts == [
        ConflictWithJudge(
            judge_id=JudgeId(1),
            other_judge_id=JudgeId(2),
            reason=JudgeJudgeConflict(kind_id=1),
            level=ConflictLevel.NEVER,
        ),
        ConflictWithJudge(
            judge_id=JudgeId(2),
            other_judge_id=JudgeId(1),
            reason=JudgeJudgeConflict(kind_id=1),
            level=ConflictLevel.NEVER,
        ),
    ]


def test_judge_has_no_conflict_with_a_judge_who_leaves_as_they_join() -> None:
    """Conflicts are worked out from where the judges would be after every move."""
    first = Seat(DebateId(1), JudgeRole.CHAIR)
    second = Seat(DebateId(2), JudgeRole.CHAIR)
    panels = _panels({2: first}, conflicts={(1, 2): ConflictLevel.NEVER})
    moves = {
        JudgeId(1): Move(Unplaced(), first, accepting=frozenset()),
        JudgeId(2): Move(first, second, accepting=frozenset()),
    }

    panels.check_moves(moves)

    assert panels.seats_after(moves) == {1: first, 2: second}


def test_unavailable_chair_can_step_down_in_their_debate() -> None:
    """A chair who does not turn up hands over to a panellist in one request."""
    chair = Seat(DebateId(1), JudgeRole.CHAIR)
    panellist = Seat(DebateId(1), JudgeRole.PANELLIST)
    panels = _panels({1: chair, 2: panellist}, unavailable=[1])
    moves = {
        JudgeId(1): Move(chair, panellist, accepting=frozenset()),
        JudgeId(2): Move(panellist, chair, accepting=frozenset()),
    }

    panels.check_moves(moves)

    assert panels.seats_after(moves) == {1: panellist, 2: chair}
