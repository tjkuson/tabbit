from collections.abc import Mapping

import pytest

from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeInstitutionConflict
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import JudgePool
from tabbit.debating.judges import JudgeSpeakerConflict
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitution
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import SharedInstitution
from tabbit.debating.judges import Speaker
from tabbit.debating.judges import SpeakerInstitutionConflict


def _judge(
    judge_id: int,
    *,
    institution_id: int | None,
    institution_conflicts: Mapping[
        JudgeInstitutionConflict,
        ConflictLevel,
    ] = frozendict(),
    speaker_conflicts: Mapping[
        tuple[int, JudgeSpeakerConflict],
        ConflictLevel,
    ] = frozendict(),
) -> Judge:
    return Judge(
        id=JudgeId(judge_id),
        institution_id=institution_id,
        institution_conflicts=institution_conflicts,
        speaker_conflicts=speaker_conflicts,
    )


@pytest.mark.parametrize(
    ("rule", "level"),
    [
        pytest.param(SameInstitutionRule.NEVER, ConflictLevel.NEVER, id="never"),
        pytest.param(SameInstitutionRule.AVOID, ConflictLevel.AVOID, id="avoid"),
    ],
)
def test_judge_has_a_conflict_with_speakers_from_their_institution(
    rule: SameInstitutionRule,
    level: ConflictLevel,
) -> None:
    """The other speaker in a composite team is not affected."""
    judge = _judge(1, institution_id=10)
    same = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})
    other = Speaker(id=2, team_id=1, institution_id=20, institution_conflicts={})

    conflicts = judge.conflicts_with_speakers([same, other], rule)

    assert conflicts == [
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=same,
            reason=SameInstitution(institution_id=10),
            level=level,
        ),
    ]


def test_people_without_an_institution_have_nothing_in_common() -> None:
    """Two of them are not from the same institution."""
    judge = _judge(1, institution_id=None)
    speaker = Speaker(id=1, team_id=1, institution_id=None, institution_conflicts={})

    conflicts = judge.conflicts_with_speakers([speaker], SameInstitutionRule.NEVER)

    assert conflicts == []


def test_ignoring_the_same_institution_keeps_recorded_conflicts() -> None:
    """The rule is only about where people are from, not what was recorded."""
    coached = JudgeInstitutionConflict(institution_id=10, kind_id=1)
    judge = _judge(
        1,
        institution_id=10,
        institution_conflicts={coached: ConflictLevel.AVOID},
    )
    speaker = Speaker(id=1, team_id=1, institution_id=10, institution_conflicts={})

    conflicts = judge.conflicts_with_speakers([speaker], SameInstitutionRule.IGNORE)

    assert conflicts == [
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=coached,
            level=ConflictLevel.AVOID,
        ),
    ]


def test_every_reason_for_a_conflict_is_listed() -> None:
    """A speaker can be covered twice by one kind of conflict, for two reasons."""
    institution = JudgeInstitutionConflict(institution_id=20, kind_id=1)
    individual = JudgeSpeakerConflict(kind_id=1)
    judge = _judge(
        1,
        institution_id=10,
        institution_conflicts={institution: ConflictLevel.NEVER},
        speaker_conflicts={(1, individual): ConflictLevel.NEVER},
    )
    speaker = Speaker(id=1, team_id=1, institution_id=20, institution_conflicts={})

    conflicts = judge.conflicts_with_speakers([speaker], SameInstitutionRule.NEVER)

    assert conflicts == [
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=institution,
            level=ConflictLevel.NEVER,
        ),
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=individual,
            level=ConflictLevel.NEVER,
        ),
    ]


def test_speaker_has_a_conflict_with_judges_from_an_institution_that_they_left() -> (
    None
):
    """The speaker is from another institution now, so the rule does not cover it."""
    left = SpeakerInstitutionConflict(institution_id=10, kind_id=1)
    judge = _judge(1, institution_id=10)
    speaker = Speaker(
        id=1,
        team_id=1,
        institution_id=20,
        institution_conflicts={left: ConflictLevel.AVOID},
    )

    conflicts = judge.conflicts_with_speakers([speaker], SameInstitutionRule.NEVER)

    assert conflicts == [
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=left,
            level=ConflictLevel.AVOID,
        ),
    ]


def test_conflicts_with_one_institution_are_conflicts_with_each_other() -> None:
    """Neither is from the institution. Each record is a reason, with its own level."""
    coached = JudgeInstitutionConflict(institution_id=30, kind_id=1)
    left = SpeakerInstitutionConflict(institution_id=30, kind_id=2)
    judge = _judge(
        1,
        institution_id=10,
        institution_conflicts={coached: ConflictLevel.NEVER},
    )
    speaker = Speaker(
        id=1,
        team_id=1,
        institution_id=20,
        institution_conflicts={left: ConflictLevel.AVOID},
    )

    conflicts = judge.conflicts_with_speakers([speaker], SameInstitutionRule.NEVER)

    assert conflicts == [
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=coached,
            level=ConflictLevel.NEVER,
        ),
        ConflictWithSpeaker(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=left,
            level=ConflictLevel.AVOID,
        ),
    ]


def test_conflict_between_two_judges_is_listed_for_each_of_them() -> None:
    """It is recorded once."""
    recorded = JudgeJudgeConflict(kind_id=1)

    pool = JudgePool(
        judges={
            JudgeId(1): _judge(1, institution_id=None),
            JudgeId(2): _judge(2, institution_id=None),
        },
        recorded_between_judges={
            frozenset({JudgeId(1), JudgeId(2)}): {recorded: ConflictLevel.AVOID},
        },
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )

    of_first = pool.list_conflicts_with_judges(JudgeId(1), pool.judges)
    of_second = pool.list_conflicts_with_judges(JudgeId(2), pool.judges)

    assert of_first == [
        ConflictWithJudge(
            judge_id=JudgeId(1),
            other_judge_id=JudgeId(2),
            reason=recorded,
            level=ConflictLevel.AVOID,
        ),
    ]
    assert of_second == [
        ConflictWithJudge(
            judge_id=JudgeId(2),
            other_judge_id=JudgeId(1),
            reason=recorded,
            level=ConflictLevel.AVOID,
        ),
    ]


@pytest.mark.parametrize(
    ("rule", "level"),
    [
        pytest.param(PanelInstitutionRule.NEVER, ConflictLevel.NEVER, id="never"),
        pytest.param(PanelInstitutionRule.AVOID, ConflictLevel.AVOID, id="avoid"),
    ],
)
def test_judges_who_share_an_institution_have_a_conflict_with_each_other(
    rule: PanelInstitutionRule,
    level: ConflictLevel,
) -> None:
    """One is from the institution, and the other only has a conflict with it."""
    coached = JudgeInstitutionConflict(institution_id=10, kind_id=1)
    first = _judge(1, institution_id=10)
    second = _judge(
        2,
        institution_id=20,
        institution_conflicts={coached: ConflictLevel.NEVER},
    )

    conflicts = first.conflicts_with_judges([second], {}, rule)

    assert conflicts == [
        ConflictWithJudge(
            judge_id=JudgeId(1),
            other_judge_id=JudgeId(2),
            reason=SharedInstitution(institution_id=10),
            level=level,
        ),
    ]


def test_ignoring_shared_institutions_keeps_conflicts_recorded_between_judges() -> None:
    """The rule is only about the institutions that judges share."""
    recorded = JudgeJudgeConflict(kind_id=1)
    first = _judge(1, institution_id=10)
    second = _judge(2, institution_id=10)

    [conflict] = first.conflicts_with_judges(
        [second],
        {frozenset({JudgeId(1), JudgeId(2)}): {recorded: ConflictLevel.AVOID}},
        PanelInstitutionRule.IGNORE,
    )

    assert conflict.reason == recorded
