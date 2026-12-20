import pytest

from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import InstitutionConflict
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import SameInstitution
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import Speaker
from tabbit.debating.judges import SpeakerConflict
from tabbit.debating.judges import find_conflicts


@pytest.mark.parametrize(
    ("rule", "level"),
    [
        (SameInstitutionRule.NEVER, ConflictLevel.NEVER),
        (SameInstitutionRule.AVOID, ConflictLevel.AVOID),
    ],
)
def test_judge_has_a_conflict_with_speakers_from_their_institution(
    rule: SameInstitutionRule,
    level: ConflictLevel,
) -> None:
    """The other speaker in a composite team is not affected."""
    judge = Judge(id=JudgeId(1), institution_id=10, recorded_conflicts={})
    same = Speaker(id=1, team_id=1, institution_id=10)
    other = Speaker(id=2, team_id=1, institution_id=20)

    conflicts = find_conflicts([judge], [same, other], rule)

    reason = SameInstitution(institution_id=10)
    assert conflicts == [
        Conflict(judge_id=JudgeId(1), speaker=same, reason=reason, level=level),
    ]


def test_people_without_an_institution_have_nothing_in_common() -> None:
    """Two of them are not from the same institution."""
    judge = Judge(id=JudgeId(1), institution_id=None, recorded_conflicts={})
    speaker = Speaker(id=1, team_id=1, institution_id=None)

    assert find_conflicts([judge], [speaker], SameInstitutionRule.NEVER) == []


def test_ignoring_the_same_institution_keeps_recorded_conflicts() -> None:
    """The rule is only about where people are from, not what was recorded."""
    coached = InstitutionConflict(institution_id=10, kind_id=1)
    judge = Judge(
        id=JudgeId(1),
        institution_id=10,
        recorded_conflicts={coached: ConflictLevel.AVOID},
    )
    speaker = Speaker(id=1, team_id=1, institution_id=10)

    conflicts = find_conflicts([judge], [speaker], SameInstitutionRule.IGNORE)

    assert conflicts == [
        Conflict(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=coached,
            level=ConflictLevel.AVOID,
        ),
    ]


def test_every_reason_is_listed() -> None:
    """A speaker can be covered twice by one kind of conflict, for two reasons."""
    institution = InstitutionConflict(institution_id=20, kind_id=1)
    individual = SpeakerConflict(speaker_id=1, kind_id=1)
    judge = Judge(
        id=JudgeId(1),
        institution_id=10,
        recorded_conflicts={
            institution: ConflictLevel.NEVER,
            individual: ConflictLevel.NEVER,
        },
    )
    speaker = Speaker(id=1, team_id=1, institution_id=20)

    conflicts = find_conflicts([judge], [speaker], SameInstitutionRule.NEVER)

    assert conflicts == [
        Conflict(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=institution,
            level=ConflictLevel.NEVER,
        ),
        Conflict(
            judge_id=JudgeId(1),
            speaker=speaker,
            reason=individual,
            level=ConflictLevel.NEVER,
        ),
    ]
