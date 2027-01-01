import collections
import dataclasses
import itertools
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.judges import AcceptedConflictWithSpeaker
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import JudgePool
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import JudgeSpeakerConflict
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import Speaker
from tabbit.debating.panel_sizes import PanelSizes
from tabbit.debating.panels import Acceptances
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced
from tabbit.debating.proposals import JudgeAllocation
from tabbit.debating.proposals import JudgeRecord
from tabbit.debating.proposals import PassedOver
from tabbit.debating.proposals import Proposal
from tabbit.debating.proposals import TabbitJudgeScoreError
from tabbit.debating.proposals import debates_by_importance
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import DebateStatus


def _allocation(
    *,
    judges: Mapping[int, tuple[int, JudgeRole]],
    by_importance: Sequence[Sequence[int]],
    seats: Mapping[int, Seat] = frozendict(),
    conflicts_with_speakers: Mapping[int, Mapping[int, ConflictLevel]] = frozendict(),
    conflicts_between_judges: Mapping[tuple[int, int], ConflictLevel] = frozendict(),
    times_judged: Mapping[int, Mapping[int, int]] = frozendict(),
    unavailable: Collection[int] = (),
    statuses: Mapping[int, DebateStatus] = frozendict(),
    panel_sizes: PanelSizes = PanelSizes.ANY,
    smallest_panel: int = 1,
) -> JudgeAllocation:
    """Give each judge a score and a highest role, and each debate one speaker.

    The speaker and their team have the same ID as the debate, and every conflict is
    of kind 1.
    """
    debate_ids = [debate_id for level in by_importance for debate_id in level]
    return JudgeAllocation(
        panels=Panels(
            pool=JudgePool(
                judges={
                    JudgeId(judge_id): Judge(
                        id=JudgeId(judge_id),
                        institution_id=None,
                        institution_conflicts={},
                        speaker_conflicts={
                            (speaker_id, JudgeSpeakerConflict(kind_id=1)): level
                            for speaker_id, level in conflicts_with_speakers.get(
                                judge_id,
                                {},
                            ).items()
                        },
                    )
                    for judge_id in judges
                },
                recorded_between_judges={
                    frozenset({JudgeId(first_id), JudgeId(second_id)}): {
                        JudgeJudgeConflict(kind_id=1): level,
                    }
                    for (first_id, second_id), level in conflicts_between_judges.items()
                },
                same_institution_rule=SameInstitutionRule.IGNORE,
                panel_institution_rule=PanelInstitutionRule.IGNORE,
            ),
            unavailable=[JudgeId(judge_id) for judge_id in unavailable],
            debates={
                DebateId(debate_id): JudgedDebate(
                    team_ids=[debate_id],
                    speakers=[
                        Speaker(
                            id=debate_id,
                            team_id=debate_id,
                            institution_id=None,
                            institution_conflicts={},
                        ),
                    ],
                    status=statuses.get(debate_id, DebateStatus.TO_BE_HELD),
                    panel={},
                )
                for debate_id in debate_ids
            },
            seats={JudgeId(judge_id): seat for judge_id, seat in seats.items()},
            acceptances=Acceptances(with_speakers={}, between_judges={}),
            with_feedback=[],
        ),
        records={
            JudgeId(judge_id): JudgeRecord(
                score,
                highest_role,
                times_judged.get(judge_id, {}),
            )
            for judge_id, (score, highest_role) in judges.items()
        },
        debates_by_importance=[
            [DebateId(debate_id) for debate_id in level] for level in by_importance
        ],
        panel_sizes=panel_sizes,
        smallest_panel=smallest_panel,
    )


def _seats(proposal: Proposal) -> dict[JudgeId, Seat]:
    return {judge_id: proposed.seat for judge_id, proposed in proposal.seats.items()}


def test_only_judges_who_are_free_and_available_are_proposed() -> None:
    """A debate keeps the chair that it has, even if a stronger judge is free."""
    allocation = _allocation(
        judges={
            1: (6, JudgeRole.CHAIR),
            2: (10, JudgeRole.CHAIR),
            3: (9, JudgeRole.CHAIR),
        },
        by_importance=[[1], [2]],
        seats={1: Seat(DebateId(1), JudgeRole.CHAIR)},
        unavailable=[3],
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {2: Seat(DebateId(2), JudgeRole.CHAIR)}
    assert proposal.passed_over == []
    assert proposal.left_out == []


def test_debate_that_has_been_held_gets_nobody() -> None:
    """Its panel records who judged it."""
    allocation = _allocation(
        judges={1: (8, JudgeRole.CHAIR)},
        by_importance=[[1], [2]],
        statuses={1: DebateStatus.HELD},
    )

    proposal = allocation.propose()

    assert proposal.to_hold_by_importance == [[2]]
    assert _seats(proposal) == {1: Seat(DebateId(2), JudgeRole.CHAIR)}


def test_judge_leaves_a_forfeited_debate_for_one_that_will_be_held() -> None:
    allocation = _allocation(
        judges={1: (8, JudgeRole.CHAIR)},
        by_importance=[[1, 2]],
        seats={1: Seat(DebateId(1), JudgeRole.CHAIR)},
        statuses={1: DebateStatus.FORFEITED},
    )

    assert allocation.propose().moves() == {
        1: Move(
            origin=Seat(DebateId(1), JudgeRole.CHAIR),
            destination=Seat(DebateId(2), JudgeRole.CHAIR),
            accepting=frozenset(),
        ),
    }


def test_debate_goes_without_a_chair_who_can_never_judge_it() -> None:
    """It says whose conflict left it without one."""
    speaker = Speaker(id=1, team_id=1, institution_id=None, institution_conflicts={})
    allocation = _allocation(
        judges={1: (8, JudgeRole.CHAIR)},
        by_importance=[[1]],
        conflicts_with_speakers={1: {1: ConflictLevel.NEVER}},
    )

    proposal = allocation.propose()

    assert proposal.seats == {}
    assert proposal.left_out == [1]
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(1),
            conflicts=[
                ConflictWithSpeaker(
                    judge_id=JudgeId(1),
                    speaker=speaker,
                    reason=JudgeSpeakerConflict(kind_id=1),
                    level=ConflictLevel.NEVER,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
    ]


def test_stronger_judge_chairs_the_debate_that_the_weaker_one_can_never_chair() -> None:
    """Both debates get a chair. The more important one says why its own is weaker."""
    speaker = Speaker(id=2, team_id=2, institution_id=None, institution_conflicts={})
    allocation = _allocation(
        judges={1: (9, JudgeRole.CHAIR), 2: (6, JudgeRole.CHAIR)},
        by_importance=[[1], [2]],
        conflicts_with_speakers={2: {2: ConflictLevel.NEVER}},
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {
        1: Seat(DebateId(2), JudgeRole.CHAIR),
        2: Seat(DebateId(1), JudgeRole.CHAIR),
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
                    reason=JudgeSpeakerConflict(kind_id=1),
                    level=ConflictLevel.NEVER,
                ),
            ],
        ),
    ]


def test_conflict_is_accepted_if_the_debate_would_go_without_a_judge() -> None:
    """The move that seats the judge accepts the conflict as it is."""
    allocation = _allocation(
        judges={1: (8, JudgeRole.CHAIR)},
        by_importance=[[1]],
        conflicts_with_speakers={1: {1: ConflictLevel.AVOID}},
    )

    assert allocation.propose().moves() == {
        1: Move(
            origin=Unplaced(),
            destination=Seat(DebateId(1), JudgeRole.CHAIR),
            accepting=frozenset(
                {
                    AcceptedConflictWithSpeaker(
                        speaker_id=1,
                        reason=JudgeSpeakerConflict(kind_id=1),
                        level=ConflictLevel.AVOID,
                    ),
                },
            ),
        ),
    }


def test_judges_who_can_never_join_the_top_debate_all_join_another() -> None:
    allocation = _allocation(
        judges={1: (8, JudgeRole.PANELLIST), 2: (7, JudgeRole.PANELLIST)},
        by_importance=[[1], [2]],
        conflicts_with_speakers={
            1: {1: ConflictLevel.NEVER},
            2: {1: ConflictLevel.NEVER},
        },
    )

    assert _seats(allocation.propose()) == {
        1: Seat(DebateId(2), JudgeRole.PANELLIST),
        2: Seat(DebateId(2), JudgeRole.PANELLIST),
    }


def test_large_panel_gets_nobody_until_the_other_has_caught_up() -> None:
    allocation = _allocation(
        judges={number: (5, JudgeRole.PANELLIST) for number in range(1, 9)},
        by_importance=[[1], [2]],
        seats={
            1: Seat(DebateId(1), JudgeRole.PANELLIST),
            2: Seat(DebateId(1), JudgeRole.PANELLIST),
            3: Seat(DebateId(1), JudgeRole.PANELLIST),
            4: Seat(DebateId(1), JudgeRole.PANELLIST),
        },
    )

    assert _seats(allocation.propose()) == {
        5: Seat(DebateId(2), JudgeRole.PANELLIST),
        6: Seat(DebateId(2), JudgeRole.PANELLIST),
        7: Seat(DebateId(2), JudgeRole.PANELLIST),
        8: Seat(DebateId(2), JudgeRole.PANELLIST),
    }


def test_trainees_are_spread_apart_from_the_judges_who_have_a_vote() -> None:
    """A trainee does not fill a panel, and a debate's trainees are counted alone."""
    allocation = _allocation(
        judges={
            1: (3, JudgeRole.TRAINEE),
            2: (7, JudgeRole.PANELLIST),
            3: (3, JudgeRole.TRAINEE),
        },
        by_importance=[[1], [2]],
        seats={1: Seat(DebateId(1), JudgeRole.TRAINEE)},
    )

    assert _seats(allocation.propose()) == {
        2: Seat(DebateId(1), JudgeRole.PANELLIST),
        3: Seat(DebateId(2), JudgeRole.TRAINEE),
    }


def test_panels_are_kept_even_when_that_costs_a_conflict() -> None:
    allocation = _allocation(
        judges={1: (8, JudgeRole.PANELLIST), 2: (6, JudgeRole.PANELLIST)},
        by_importance=[[1], [2]],
        conflicts_with_speakers={
            1: {2: ConflictLevel.AVOID},
            2: {2: ConflictLevel.AVOID},
        },
    )

    assert _seats(allocation.propose()) == {
        1: Seat(DebateId(1), JudgeRole.PANELLIST),
        2: Seat(DebateId(2), JudgeRole.PANELLIST),
    }


def test_panellist_joins_a_less_important_debate_to_spare_a_conflict() -> None:
    allocation = _allocation(
        judges={1: (8, JudgeRole.PANELLIST)},
        by_importance=[[1], [2]],
        conflicts_with_speakers={1: {1: ConflictLevel.AVOID}},
    )

    assert _seats(allocation.propose()) == {
        1: Seat(DebateId(2), JudgeRole.PANELLIST),
    }


def test_weaker_judge_chairs_to_spare_a_conflict_that_is_best_avoided() -> None:
    """The debate says which stronger judge was passed over for its chair, and why."""
    speaker = Speaker(id=1, team_id=1, institution_id=None, institution_conflicts={})
    allocation = _allocation(
        judges={1: (9, JudgeRole.CHAIR), 2: (6, JudgeRole.CHAIR)},
        by_importance=[[1], [2]],
        conflicts_with_speakers={1: {1: ConflictLevel.AVOID}},
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {
        1: Seat(DebateId(2), JudgeRole.CHAIR),
        2: Seat(DebateId(1), JudgeRole.CHAIR),
    }
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(1),
            conflicts=[
                ConflictWithSpeaker(
                    judge_id=JudgeId(1),
                    speaker=speaker,
                    reason=JudgeSpeakerConflict(kind_id=1),
                    level=ConflictLevel.AVOID,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
    ]


@pytest.mark.parametrize(
    "by_importance",
    [
        pytest.param([[2], [1]], id="more important"),
        pytest.param([[1, 2]], id="as important"),
    ],
)
def test_judge_who_chairs_a_debate_that_matters_as_much_or_more_is_not_passed_over(
    by_importance: list[list[int]],
) -> None:
    """They are where they should be, whatever conflict they have with another debate."""
    allocation = _allocation(
        judges={1: (9, JudgeRole.CHAIR), 2: (6, JudgeRole.CHAIR)},
        by_importance=by_importance,
        conflicts_with_speakers={1: {1: ConflictLevel.AVOID}},
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {
        1: Seat(DebateId(2), JudgeRole.CHAIR),
        2: Seat(DebateId(1), JudgeRole.CHAIR),
    }
    assert proposal.passed_over == []


@pytest.mark.parametrize("panel_sizes", PanelSizes)
def test_stronger_judges_join_the_debate_where_weaker_ones_have_a_conflict(
    panel_sizes: PanelSizes,
) -> None:
    allocation = _allocation(
        judges={
            1: (8, JudgeRole.CHAIR),
            2: (8, JudgeRole.CHAIR),
            3: (7, JudgeRole.PANELLIST),
            4: (6, JudgeRole.PANELLIST),
            5: (5, JudgeRole.PANELLIST),
            6: (4, JudgeRole.PANELLIST),
        },
        by_importance=[[1], [2]],
        seats={
            1: Seat(DebateId(1), JudgeRole.CHAIR),
            2: Seat(DebateId(2), JudgeRole.CHAIR),
        },
        conflicts_with_speakers={
            5: {2: ConflictLevel.AVOID},
            6: {2: ConflictLevel.AVOID},
        },
        panel_sizes=panel_sizes,
        smallest_panel=3,
    )

    assert _seats(allocation.propose()) == {
        3: Seat(DebateId(2), JudgeRole.PANELLIST),
        4: Seat(DebateId(2), JudgeRole.PANELLIST),
        5: Seat(DebateId(1), JudgeRole.PANELLIST),
        6: Seat(DebateId(1), JudgeRole.PANELLIST),
    }


def test_conflicts_with_two_speakers_of_one_team_count_once() -> None:
    """Either debate would cost the judge one conflict, so they chair the top one."""
    first = Speaker(id=1, team_id=1, institution_id=None, institution_conflicts={})
    second = Speaker(id=2, team_id=1, institution_id=None, institution_conflicts={})
    other = Speaker(id=3, team_id=2, institution_id=None, institution_conflicts={})
    allocation = _allocation(
        judges={1: (8, JudgeRole.CHAIR)},
        by_importance=[[1], [2]],
        conflicts_with_speakers={
            1: {
                1: ConflictLevel.AVOID,
                2: ConflictLevel.AVOID,
                3: ConflictLevel.AVOID,
            },
        },
    )
    panels = dataclasses.replace(
        allocation.panels,
        debates={
            DebateId(1): JudgedDebate(
                team_ids=[1],
                speakers=[first, second],
                status=DebateStatus.TO_BE_HELD,
                panel={},
            ),
            DebateId(2): JudgedDebate(
                team_ids=[2],
                speakers=[other],
                status=DebateStatus.TO_BE_HELD,
                panel={},
            ),
        },
    )

    proposal = dataclasses.replace(allocation, panels=panels).propose()

    assert _seats(proposal) == {1: Seat(DebateId(1), JudgeRole.CHAIR)}


def test_larger_panel_goes_to_the_more_important_debate() -> None:
    """Judge 5 can never join it, so the two stronger judges do."""
    allocation = _allocation(
        judges={
            1: (9, JudgeRole.CHAIR),
            2: (9, JudgeRole.CHAIR),
            3: (8, JudgeRole.PANELLIST),
            4: (7, JudgeRole.PANELLIST),
            5: (1, JudgeRole.PANELLIST),
        },
        by_importance=[[1], [2]],
        seats={
            1: Seat(DebateId(1), JudgeRole.CHAIR),
            2: Seat(DebateId(2), JudgeRole.CHAIR),
        },
        conflicts_with_speakers={5: {1: ConflictLevel.NEVER}},
    )

    assert _seats(allocation.propose()) == {
        3: Seat(DebateId(1), JudgeRole.PANELLIST),
        4: Seat(DebateId(1), JudgeRole.PANELLIST),
        5: Seat(DebateId(2), JudgeRole.PANELLIST),
    }


def test_stronger_judges_chair_the_more_important_debates() -> None:
    """Nobody is given a role above their highest, however strong they are."""
    allocation = _allocation(
        judges={
            1: (7, JudgeRole.CHAIR),
            2: (9, JudgeRole.CHAIR),
            3: (10, JudgeRole.PANELLIST),
        },
        by_importance=[[3], [2], [1]],
    )

    assert _seats(allocation.propose()) == {
        1: Seat(DebateId(2), JudgeRole.CHAIR),
        2: Seat(DebateId(3), JudgeRole.CHAIR),
        3: Seat(DebateId(1), JudgeRole.PANELLIST),
    }


def test_stronger_panellists_join_smaller_panels_and_then_more_important_debates() -> (
    None
):
    """Debate 1 is the most important, but has a judge already."""
    allocation = _allocation(
        judges={
            1: (6, JudgeRole.PANELLIST),
            2: (8, JudgeRole.PANELLIST),
            3: (7, JudgeRole.PANELLIST),
            4: (5, JudgeRole.PANELLIST),
        },
        by_importance=[[1], [2], [3]],
        seats={4: Seat(DebateId(1), JudgeRole.PANELLIST)},
    )

    assert _seats(allocation.propose()) == {
        1: Seat(DebateId(1), JudgeRole.PANELLIST),
        2: Seat(DebateId(2), JudgeRole.PANELLIST),
        3: Seat(DebateId(3), JudgeRole.PANELLIST),
    }


def test_stronger_judge_joins_the_weaker_panel_of_debates_that_are_level() -> None:
    allocation = _allocation(
        judges={
            1: (6, JudgeRole.CHAIR),
            2: (9, JudgeRole.CHAIR),
            3: (5, JudgeRole.PANELLIST),
            4: (8, JudgeRole.PANELLIST),
        },
        by_importance=[[1, 2]],
        seats={
            1: Seat(DebateId(1), JudgeRole.CHAIR),
            2: Seat(DebateId(2), JudgeRole.CHAIR),
        },
    )

    assert _seats(allocation.propose()) == {
        3: Seat(DebateId(2), JudgeRole.PANELLIST),
        4: Seat(DebateId(1), JudgeRole.PANELLIST),
    }


def test_judge_is_kept_from_the_teams_that_they_have_judged_most_often() -> None:
    """Strength counts for more, so only judges with the same score change places."""
    allocation = _allocation(
        judges={
            1: (9, JudgeRole.CHAIR),
            2: (7, JudgeRole.CHAIR),
            3: (7, JudgeRole.CHAIR),
        },
        by_importance=[[1], [2], [3]],
        times_judged={1: {1: 3}, 2: {2: 1}, 3: {2: 3, 3: 1}},
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {
        1: Seat(DebateId(1), JudgeRole.CHAIR),
        2: Seat(DebateId(2), JudgeRole.CHAIR),
        3: Seat(DebateId(3), JudgeRole.CHAIR),
    }
    assert proposal.seats[JudgeId(1)].judged_before == {1: 3}


def test_judge_has_judged_a_team_before_even_if_it_has_no_speakers_now() -> None:
    allocation = _allocation(
        judges={1: (8, JudgeRole.CHAIR)},
        by_importance=[[1]],
        times_judged={1: {1: 2}},
    )
    debate = JudgedDebate(
        team_ids=[1],
        speakers=[],
        status=DebateStatus.TO_BE_HELD,
        panel={},
    )
    panels = dataclasses.replace(allocation.panels, debates={DebateId(1): debate})

    proposal = dataclasses.replace(allocation, panels=panels).propose()

    assert proposal.seats[JudgeId(1)].judged_before == {1: 2}


@pytest.mark.parametrize(
    ("judge_count", "debate_count", "sizes", "left_out_count"),
    [
        pytest.param(4, 2, {1: 2, 2: 2}, 0, id="too few to fill every panel"),
        pytest.param(4, 1, {1: 3}, 1, id="one without a partner"),
        pytest.param(8, 2, {1: 5, 2: 3}, 0, id="two join the top debate"),
        pytest.param(17, 3, {1: 7, 2: 5, 3: 5}, 0, id="fives before sevens"),
    ],
)
def test_judges_join_in_twos_once_panels_that_must_be_odd_have_three(
    judge_count: int,
    debate_count: int,
    sizes: dict[int, int],
    left_out_count: int,
) -> None:
    allocation = _allocation(
        judges={number: (5, JudgeRole.CHAIR) for number in range(1, judge_count + 1)},
        by_importance=[[number] for number in range(1, debate_count + 1)],
        panel_sizes=PanelSizes.ODD,
        smallest_panel=3,
    )

    proposal = allocation.propose()

    proposed_sizes = collections.Counter(
        seat.debate_id for seat in _seats(proposal).values()
    )
    assert proposed_sizes == sizes
    assert len(proposal.left_out) == left_out_count


def test_panel_that_was_left_even_by_hand_is_made_odd_before_two_join_another() -> None:
    """The panel of four gets its fifth judge, though the other debate matters more."""
    allocation = _allocation(
        judges={number: (10 - number, JudgeRole.CHAIR) for number in range(1, 10)},
        by_importance=[[1], [2]],
        seats={
            1: Seat(DebateId(1), JudgeRole.CHAIR),
            2: Seat(DebateId(1), JudgeRole.PANELLIST),
            3: Seat(DebateId(1), JudgeRole.PANELLIST),
            4: Seat(DebateId(2), JudgeRole.CHAIR),
            5: Seat(DebateId(2), JudgeRole.PANELLIST),
            6: Seat(DebateId(2), JudgeRole.PANELLIST),
            7: Seat(DebateId(2), JudgeRole.PANELLIST),
        },
        panel_sizes=PanelSizes.ODD,
        smallest_panel=3,
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {8: Seat(DebateId(2), JudgeRole.PANELLIST)}
    assert proposal.left_out == [9]


def test_panellists_leave_a_place_for_the_chair_on_a_panel_that_must_be_odd() -> None:
    allocation = _allocation(
        judges={number: (5, JudgeRole.PANELLIST) for number in range(1, 4)},
        by_importance=[[1]],
        panel_sizes=PanelSizes.ODD,
        smallest_panel=3,
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {
        1: Seat(DebateId(1), JudgeRole.PANELLIST),
        2: Seat(DebateId(1), JudgeRole.PANELLIST),
    }
    assert proposal.left_out == [3]


def test_stronger_judge_makes_way_for_one_who_can_join_no_other_panel() -> None:
    """Judge 3 leaves debate 1 to judge 5, so both panels are full."""
    allocation = _allocation(
        judges={
            1: (9, JudgeRole.CHAIR),
            2: (8, JudgeRole.CHAIR),
            3: (7, JudgeRole.PANELLIST),
            4: (6, JudgeRole.PANELLIST),
            5: (5, JudgeRole.PANELLIST),
            6: (4, JudgeRole.PANELLIST),
        },
        by_importance=[[1], [2]],
        conflicts_with_speakers={5: {2: ConflictLevel.NEVER}},
        conflicts_between_judges={(3, 5): ConflictLevel.NEVER},
        panel_sizes=PanelSizes.ODD,
        smallest_panel=3,
    )

    assert _seats(allocation.propose()) == {
        1: Seat(DebateId(1), JudgeRole.CHAIR),
        2: Seat(DebateId(2), JudgeRole.CHAIR),
        3: Seat(DebateId(2), JudgeRole.PANELLIST),
        4: Seat(DebateId(1), JudgeRole.PANELLIST),
        5: Seat(DebateId(1), JudgeRole.PANELLIST),
        6: Seat(DebateId(2), JudgeRole.PANELLIST),
    }


def test_weaker_judge_chairs_if_the_panel_would_not_be_full_with_a_stronger_one() -> (
    None
):
    """The debate says which stronger judges were passed over for its chair, and why."""
    allocation = _allocation(
        judges={
            1: (10, JudgeRole.CHAIR),
            2: (9, JudgeRole.CHAIR),
            3: (8, JudgeRole.CHAIR),
            4: (7, JudgeRole.PANELLIST),
            5: (6, JudgeRole.PANELLIST),
        },
        by_importance=[[1]],
        conflicts_between_judges={
            (1, 3): ConflictLevel.NEVER,
            (1, 4): ConflictLevel.NEVER,
            (2, 3): ConflictLevel.NEVER,
            (2, 5): ConflictLevel.NEVER,
        },
        panel_sizes=PanelSizes.ODD,
        smallest_panel=3,
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {
        3: Seat(DebateId(1), JudgeRole.CHAIR),
        4: Seat(DebateId(1), JudgeRole.PANELLIST),
        5: Seat(DebateId(1), JudgeRole.PANELLIST),
    }
    assert proposal.left_out == [1, 2]
    assert proposal.passed_over == [
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(1),
            conflicts=[
                ConflictWithJudge(
                    judge_id=JudgeId(1),
                    other_judge_id=JudgeId(4),
                    reason=JudgeJudgeConflict(kind_id=1),
                    level=ConflictLevel.NEVER,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
        PassedOver(
            debate_id=DebateId(1),
            judge_id=JudgeId(2),
            conflicts=[
                ConflictWithJudge(
                    judge_id=JudgeId(2),
                    other_judge_id=JudgeId(5),
                    reason=JudgeJudgeConflict(kind_id=1),
                    level=ConflictLevel.NEVER,
                ),
            ],
            chair_conflicts_if_swapped=[],
        ),
    ]


def test_debate_keeps_its_only_chair_even_if_they_can_never_sit_with_the_others() -> (
    None
):
    """A chair on their own counts for more than two panellists without one."""
    allocation = _allocation(
        judges={
            1: (9, JudgeRole.CHAIR),
            2: (8, JudgeRole.PANELLIST),
            3: (7, JudgeRole.PANELLIST),
        },
        by_importance=[[1]],
        conflicts_between_judges={
            (1, 2): ConflictLevel.NEVER,
            (1, 3): ConflictLevel.NEVER,
        },
        panel_sizes=PanelSizes.ODD,
        smallest_panel=3,
    )

    proposal = allocation.propose()

    assert _seats(proposal) == {1: Seat(DebateId(1), JudgeRole.CHAIR)}
    assert proposal.left_out == [2, 3]


def rounds_with_spare_judges() -> st.SearchStrategy[JudgeAllocation]:
    """Draw conflicts that five judges can never accept, for two debates with a chair."""
    judge_pairs = list(itertools.combinations(range(3, 8), 2))
    return st.builds(
        _allocation,
        judges=st.just({number: (5, JudgeRole.CHAIR) for number in range(1, 8)}),
        by_importance=st.just([[1], [2]]),
        seats=st.just(
            {
                1: Seat(DebateId(1), JudgeRole.CHAIR),
                2: Seat(DebateId(2), JudgeRole.CHAIR),
            },
        ),
        conflicts_with_speakers=st.dictionaries(
            st.integers(3, 7),
            st.dictionaries(st.integers(1, 2), st.just(ConflictLevel.NEVER)),
        ),
        conflicts_between_judges=st.dictionaries(
            st.sampled_from(judge_pairs),
            st.just(ConflictLevel.NEVER),
        ),
        panel_sizes=st.just(PanelSizes.ODD),
        smallest_panel=st.sampled_from([1, 3]),
    )


@given(allocation=rounds_with_spare_judges())
def test_panel_that_must_be_odd_is_even_only_if_it_is_too_small(
    allocation: JudgeAllocation,
) -> None:
    seats = allocation.panels.seats_after(allocation.propose().moves())

    sizes = collections.Counter(seat.debate_id for seat in seats.values())
    full = [size for size in sizes.values() if size >= allocation.smallest_panel]
    assert [size for size in full if size % 2 == 0] == []


@given(allocation=rounds_with_spare_judges())
def test_nobody_is_left_out_who_could_join_a_panel_that_is_too_small(
    allocation: JudgeAllocation,
) -> None:
    """They all have a conflict there that they can never accept."""
    proposal = allocation.propose()

    seats = allocation.panels.seats_after(proposal.moves())
    sizes = collections.Counter(seat.debate_id for seat in seats.values())
    too_small = [
        debate_id
        for debate_id in allocation.panels.debates
        if sizes[debate_id] < allocation.smallest_panel
    ]
    for debate_id, judge_id in itertools.product(too_small, proposal.left_out):
        with_judge = seats | {judge_id: Seat(debate_id, JudgeRole.PANELLIST)}
        conflicts = allocation.panels.conflicts_in(judge_id, with_judge)
        assert ConflictLevel.NEVER in {conflict.level for conflict in conflicts}


@given(allocation=rounds_with_spare_judges())
def test_no_two_judges_are_left_out_who_could_join_a_panel_together(
    allocation: JudgeAllocation,
) -> None:
    """In every debate, one of them has a conflict that they can never accept."""
    proposal = allocation.propose()

    seats = allocation.panels.seats_after(proposal.moves())
    for debate_id, (first_id, second_id) in itertools.product(
        allocation.panels.debates,
        itertools.combinations(proposal.left_out, 2),
    ):
        seat = Seat(debate_id, JudgeRole.PANELLIST)
        with_both = seats | {first_id: seat, second_id: seat}
        conflicts = [
            *allocation.panels.conflicts_in(first_id, with_both),
            *allocation.panels.conflicts_in(second_id, with_both),
        ]
        assert ConflictLevel.NEVER in {conflict.level for conflict in conflicts}


@st.composite
def allocations(draw: st.DrawFn) -> JudgeAllocation:
    """Draw a round of six judges and three debates, which some of them are on."""
    judge_ids = st.integers(1, 6)
    debate_ids = st.integers(1, 3)
    pairs = list(itertools.combinations(range(1, 7), 2))
    levels = st.sampled_from(ConflictLevel)
    panellists = draw(
        st.dictionaries(
            judge_ids,
            st.builds(Seat, debate_ids, st.just(JudgeRole.PANELLIST)),
        ),
    )
    chair_of = draw(st.dictionaries(debate_ids, judge_ids))
    chairs = {
        judge_id: Seat(DebateId(debate_id), JudgeRole.CHAIR)
        for debate_id, judge_id in chair_of.items()
    }
    return _allocation(
        judges=draw(
            st.fixed_dictionaries(
                {
                    judge_id: st.tuples(st.integers(1, 3), st.sampled_from(JudgeRole))
                    for judge_id in range(1, 7)
                },
            ),
        ),
        by_importance=draw(
            st.sampled_from(
                [[[1], [2], [3]], [[1], [2, 3]], [[1, 2], [3]], [[1, 2, 3]]],
            ),
        ),
        seats=panellists | chairs,
        conflicts_with_speakers=draw(
            st.dictionaries(judge_ids, st.dictionaries(debate_ids, levels)),
        ),
        conflicts_between_judges=draw(st.dictionaries(st.sampled_from(pairs), levels)),
        unavailable=draw(st.sets(judge_ids)),
        statuses=draw(st.dictionaries(debate_ids, st.sampled_from(DebateStatus))),
        panel_sizes=draw(st.sampled_from(PanelSizes)),
        smallest_panel=draw(st.sampled_from([1, 3])),
    )


@given(allocation=allocations())
def test_proposed_moves_pass_the_checks_that_moves_by_hand_do(
    allocation: JudgeAllocation,
) -> None:
    """They can be made as they are, and nobody has a conflict that rules them out."""
    proposal = allocation.propose()

    allocation.panels.check_moves(proposal.moves())
    levels = {
        conflict.level
        for proposed in proposal.seats.values()
        for conflict in proposed.conflicts
    }
    assert ConflictLevel.NEVER not in levels


def test_judge_needs_a_score_above_zero() -> None:
    """A score of zero would make every seat worth the same."""
    with pytest.raises(TabbitJudgeScoreError):
        JudgeRecord(0, JudgeRole.CHAIR, times_judged={})


def test_debates_are_as_important_as_the_points_of_their_teams() -> None:
    """Debates whose teams have as many points between them are equally important."""
    by_importance = debates_by_importance(
        {DebateId(20): [2, 5], DebateId(30): [1, 6], DebateId(40): [3, 4]},
        brackets={1: 3, 2: 3, 3: 2, 4: 2, 5: 0, 6: 0},
    )

    assert by_importance == [[DebateId(40)], [DebateId(20), DebateId(30)]]
