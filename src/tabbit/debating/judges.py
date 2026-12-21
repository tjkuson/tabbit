"""The rules for who can judge whom."""

import enum
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final
from typing import NewType
from typing import assert_never
from typing import final

from tabbit.exceptions import TabbitError

ALLOWED_BASE_SCORES: Final = range(1, 11)

JudgeId = NewType("JudgeId", int)


@final
class TabbitJudgesNotFoundError(TabbitError):
    def __init__(self, judge_ids: Collection[int]) -> None:
        super().__init__(f"Judges {sorted(judge_ids)} were not found.")
        self.judge_ids = judge_ids


@final
class JudgeRole(enum.Enum):
    """What a judge does in a debate. A trainee does not have a vote."""

    CHAIR = "chair"
    PANELLIST = "panellist"
    TRAINEE = "trainee"

    def outranks(self, other: JudgeRole) -> bool:
        """Say whether this role is above another. The roles are listed from the top."""
        roles = list(JudgeRole)
        return roles.index(self) < roles.index(other)


@final
class ConflictLevel(enum.Enum):
    """Whether a judge with a conflict can still judge if nobody better is free."""

    NEVER = "never"
    AVOID = "avoid"

    def is_as_bad_as(self, other: ConflictLevel) -> bool:
        """Say whether this level is the other, or worse. The worst is listed first."""
        levels = list(ConflictLevel)
        return levels.index(self) <= levels.index(other)


@final
class SameInstitutionRule(enum.Enum):
    """What a tournament does if a judge and a speaker are from one institution."""

    NEVER = "never"
    AVOID = "avoid"
    IGNORE = "ignore"


@final
class PanelInstitutionRule(enum.Enum):
    """What a tournament does if two judges on a debate share an institution."""

    NEVER = "never"
    AVOID = "avoid"
    IGNORE = "ignore"


@final
@dataclass(frozen=True, slots=True)
class SameInstitution:
    """The judge and the speaker are from the same institution."""

    institution_id: int


@final
@dataclass(frozen=True, slots=True)
class JudgeInstitutionConflict:
    """A conflict was recorded between the judge and an institution.

    The speaker is from the institution, or has a conflict with it too.
    """

    institution_id: int
    kind_id: int


@final
@dataclass(frozen=True, slots=True)
class JudgeSpeakerConflict:
    """A conflict was recorded between the judge and the speaker."""

    kind_id: int


@final
@dataclass(frozen=True, slots=True)
class SpeakerInstitutionConflict:
    """A conflict was recorded between the speaker and an institution.

    The judge is from the institution, or has a conflict with it too.
    """

    institution_id: int
    kind_id: int


@final
@dataclass(frozen=True, slots=True)
class JudgeJudgeConflict:
    """A conflict was recorded between the two judges."""

    kind_id: int


@final
@dataclass(frozen=True, slots=True)
class SharedInstitution:
    """The two judges share an institution.

    Each of them is from it, or has a conflict with it.
    """

    institution_id: int


type ReasonWithSpeaker = (
    SameInstitution
    | JudgeInstitutionConflict
    | JudgeSpeakerConflict
    | SpeakerInstitutionConflict
)

type ReasonWithJudge = SharedInstitution | JudgeJudgeConflict

type ConflictsBetweenJudges = Mapping[
    frozenset[JudgeId],
    Mapping[JudgeJudgeConflict, ConflictLevel],
]


@final
@dataclass(frozen=True, slots=True)
class Speaker:
    """A speaker, and the level of each conflict recorded for them."""

    id: int
    team_id: int
    institution_id: int | None
    institution_conflicts: Mapping[SpeakerInstitutionConflict, ConflictLevel]

    def is_linked_to(self, institution_id: int) -> bool:
        """Say whether the speaker is from an institution, or has a conflict with it."""
        return self.institution_id == institution_id or any(
            conflict.institution_id == institution_id
            for conflict in self.institution_conflicts
        )


@final
@dataclass(frozen=True, slots=True)
class ConflictWithSpeaker:
    """One reason why a judge should not judge a speaker, and how much it matters."""

    judge_id: JudgeId
    speaker: Speaker
    reason: ReasonWithSpeaker
    level: ConflictLevel


@final
@dataclass(frozen=True, slots=True)
class ConflictWithJudge:
    """One reason why a judge should not be on a panel with another judge.

    Each of the two judges has the conflict with the other.
    """

    judge_id: JudgeId
    other_judge_id: JudgeId
    reason: ReasonWithJudge
    level: ConflictLevel


type Conflict = ConflictWithSpeaker | ConflictWithJudge


@final
@dataclass(frozen=True, slots=True)
class Judge:
    """A judge, and the level of each conflict recorded for them.

    A conflict with a single speaker is found by the speaker's ID and the reason. One
    with another judge is recorded for the two of them, so it is not here.
    """

    id: JudgeId
    institution_id: int | None
    institution_conflicts: Mapping[JudgeInstitutionConflict, ConflictLevel]
    speaker_conflicts: Mapping[tuple[int, JudgeSpeakerConflict], ConflictLevel]

    def is_linked_to(self, institution_id: int) -> bool:
        """Say whether the judge is from an institution, or has a conflict with it."""
        return institution_id in self.linked_institution_ids()

    def linked_institution_ids(self) -> set[int]:
        """Give the institutions that the judge is from, or has a conflict with."""
        recorded = {conflict.institution_id for conflict in self.institution_conflicts}
        if self.institution_id is None:
            return recorded

        return recorded | {self.institution_id}

    def conflicts_with_speakers(
        self,
        speakers: Iterable[Speaker],
        same_institution_rule: SameInstitutionRule,
    ) -> list[ConflictWithSpeaker]:
        """List the judge's conflicts with speakers, one for each reason.

        A conflict with an institution is with everyone who is from it, and with
        everyone who has a conflict with it too.
        """
        return [
            ConflictWithSpeaker(
                judge_id=self.id,
                speaker=speaker,
                reason=reason,
                level=level,
            )
            for speaker in speakers
            for reason, level in self._reasons_not_to_judge(
                speaker,
                same_institution_rule,
            ).items()
        ]

    def conflicts_with_judges(
        self,
        others: Iterable[Judge],
        recorded_between_judges: ConflictsBetweenJudges,
        panel_institution_rule: PanelInstitutionRule,
    ) -> list[ConflictWithJudge]:
        """List the judge's conflicts with other judges, one for each reason.

        Two judges share every institution that each of them is from, or has a
        conflict with. A judge has no conflict with themselves.
        """
        return [
            ConflictWithJudge(
                judge_id=self.id,
                other_judge_id=other.id,
                reason=reason,
                level=level,
            )
            for other in others
            if other.id != self.id
            for reason, level in self._reasons_not_to_sit_with(
                other,
                recorded_between_judges,
                panel_institution_rule,
            ).items()
        ]

    def _reasons_not_to_sit_with(
        self,
        other: Judge,
        recorded_between_judges: ConflictsBetweenJudges,
        panel_institution_rule: PanelInstitutionRule,
    ) -> dict[ReasonWithJudge, ConflictLevel]:
        nothing_recorded: dict[JudgeJudgeConflict, ConflictLevel] = {}
        judge_ids = frozenset({self.id, other.id})
        return {
            **self._shared_institutions(other, panel_institution_rule),
            **recorded_between_judges.get(judge_ids, nothing_recorded),
        }

    def _shared_institutions(
        self,
        other: Judge,
        panel_institution_rule: PanelInstitutionRule,
    ) -> dict[SharedInstitution, ConflictLevel]:
        match panel_institution_rule:
            case PanelInstitutionRule.NEVER:
                level = ConflictLevel.NEVER
            case PanelInstitutionRule.AVOID:
                level = ConflictLevel.AVOID
            case PanelInstitutionRule.IGNORE:
                return {}
            case _:  # pragma: no cover
                assert_never(panel_institution_rule)

        shared = self.linked_institution_ids() & other.linked_institution_ids()
        return {
            SharedInstitution(institution_id): level
            for institution_id in sorted(shared)
        }

    def _reasons_not_to_judge(
        self,
        speaker: Speaker,
        same_institution_rule: SameInstitutionRule,
    ) -> dict[ReasonWithSpeaker, ConflictLevel]:
        with_institutions = {
            reason: level
            for reason, level in self.institution_conflicts.items()
            if speaker.is_linked_to(reason.institution_id)
        }
        with_speaker = {
            reason: level
            for (speaker_id, reason), level in self.speaker_conflicts.items()
            if speaker_id == speaker.id
        }
        of_speaker = {
            reason: level
            for reason, level in speaker.institution_conflicts.items()
            if self.is_linked_to(reason.institution_id)
        }
        return {
            **self._same_institution(speaker, same_institution_rule),
            **with_institutions,
            **with_speaker,
            **of_speaker,
        }

    def _same_institution(
        self,
        speaker: Speaker,
        same_institution_rule: SameInstitutionRule,
    ) -> dict[SameInstitution, ConflictLevel]:
        if self.institution_id is None or speaker.institution_id != self.institution_id:
            return {}

        reason = SameInstitution(self.institution_id)
        match same_institution_rule:
            case SameInstitutionRule.NEVER:
                return {reason: ConflictLevel.NEVER}
            case SameInstitutionRule.AVOID:
                return {reason: ConflictLevel.AVOID}
            case SameInstitutionRule.IGNORE:
                return {}
            case _:  # pragma: no cover
                assert_never(same_institution_rule)


def find_conflicts(
    judges: Collection[Judge],
    speakers: Collection[Speaker],
    recorded_between_judges: ConflictsBetweenJudges,
    same_institution_rule: SameInstitutionRule,
    panel_institution_rule: PanelInstitutionRule,
) -> list[Conflict]:
    """List every conflict that a judge has with a speaker or with another judge.

    A conflict between two judges is listed for each of them.
    """
    conflicts: list[Conflict] = []
    for judge in judges:
        conflicts += judge.conflicts_with_speakers(speakers, same_institution_rule)
        conflicts += judge.conflicts_with_judges(
            judges,
            recorded_between_judges,
            panel_institution_rule,
        )
    return conflicts
