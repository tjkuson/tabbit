"""What was typed on the page for the result of a WSDC debate, and what it comes to."""

import enum
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import asdict
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating import wsdc
from tabbit.debating.judges import JudgeId
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.results import Refused

type Choice = PositiveInt64 | Literal[""]

NotAllowed = sentinel("NotAllowed")


@final
class Component(enum.Enum):
    """What a judge marks in a speech."""

    STYLE = "style"
    CONTENT = "content"
    STRATEGY = "strategy"
    POINTS_OF_INFORMATION = "points_of_information"

    @property
    def label(self) -> str:
        return self.value.replace("_", " ")

    @property
    def can_be_blank(self) -> bool:
        return self is Component.POINTS_OF_INFORMATION


@final
class Speech(enum.Enum):
    """The speeches of a team, in speaking order."""

    FIRST = "first"
    SECOND = "second"
    THIRD = "third"
    REPLY = "reply"

    @property
    def label(self) -> str:
        return self.value if self is Speech.REPLY else f"{self.value} speech"

    @property
    def mark_ranges(self) -> dict[Component, wsdc.MarkRange]:
        match self:
            case Speech.FIRST | Speech.SECOND | Speech.THIRD:
                return {
                    Component.STYLE: wsdc.SubstantiveMarks.style_range,
                    Component.CONTENT: wsdc.SubstantiveMarks.content_range,
                    Component.STRATEGY: wsdc.SubstantiveMarks.strategy_range,
                    Component.POINTS_OF_INFORMATION: (
                        wsdc.SubstantiveMarks.points_of_information_range
                    ),
                }
            case Speech.REPLY:
                return {
                    Component.STYLE: wsdc.ReplyMarks.style_range,
                    Component.CONTENT: wsdc.ReplyMarks.content_range,
                    Component.STRATEGY: wsdc.ReplyMarks.strategy_range,
                }
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True)
class JudgesOfResult:
    """The judges with a vote, from the chair down, and those absent who have left.

    `names` has every judge in the tournament, by ID.
    """

    with_vote: Sequence[Judge]
    absent_and_gone: Sequence[Judge]
    names: Mapping[int, str]


@final
@dataclass(frozen=True, slots=True)
class RefusedSpeech:
    """The components of a speech that need another mark, and why."""

    components: Collection[Component]
    reason: str


type CheckedSpeech = wsdc.SubstantiveMarks | wsdc.ReplyMarks | RefusedSpeech


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedBallot:
    """What a ballot comes to so far, by team.

    `team_marks` only has the teams with every mark that they need, and none that is
    not allowed.
    """

    has_every_mark: bool
    speeches: Mapping[int, Mapping[Speech, CheckedSpeech]]
    team_marks: Mapping[int, wsdc.TeamMarks]
    outcome: wsdc.JudgeBallot | Refused

    def describe(self, debate: DebateDetails) -> str:
        totals = [
            f"{team.name} {self.team_marks[team.id].total:g}"
            if team.id in self.team_marks
            else f"{team.name} not finished"
            for team in debate.teams.values()
        ]
        match self.outcome:
            case wsdc.JudgeBallot(vote=vote):
                return f"{', '.join(totals)}, votes for {debate.teams[vote].name}"
            case Refused():
                return f"{', '.join(totals)}, no vote"
            case _:  # pragma: no cover
                assert_never(self.outcome)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedDecision:
    """What the page comes to so far.

    `ballots` has those of the judges with a vote who are not ticked as absent.
    """

    ballots: Mapping[int, CheckedBallot]
    speakers: Mapping[int, wsdc.TeamSpeakers | Refused]
    outcome: wsdc.PanelDecision | Refused

    def explain(self) -> list[str]:
        """Say why there is no decision, once the ballots have every mark."""
        has_every_mark = all(ballot.has_every_mark for ballot in self.ballots.values())
        match self.outcome:
            case Refused(reasons=reasons):
                return [*reasons] if has_every_mark else []
            case wsdc.PanelDecision():
                return []
            case _:  # pragma: no cover
                assert_never(self.outcome)


@final
class DraftSpeakers(BaseModel):
    """Who gave each of a team's speeches, and in whose place if not their own."""

    model_config = ConfigDict(extra="forbid")

    gave: dict[Speech, Choice] = {}
    in_place_of: dict[Speech, Choice] = {}

    @classmethod
    def from_domain(cls, speakers: wsdc.TeamSpeakers) -> Self:
        speaker_ids = [*speakers.substantive, speakers.reply]
        announced = zip(Speech, speakers.announced, speakers.substantive, strict=False)
        return cls(
            gave=dict(zip(Speech, speaker_ids, strict=True)),
            in_place_of={
                speech: announced_id
                for speech, announced_id, speaker_id in announced
                if announced_id != speaker_id
            },
        )

    def check(self, team: TeamDetails) -> wsdc.TeamSpeakers | Refused:
        """Work out who spoke, from the menus that have one of the team's speakers."""
        gave = _keep_speakers(self.gave, team)
        in_place_of = _keep_speakers(self.in_place_of, team)
        missing = [speech.label for speech in Speech if speech not in gave]
        if len(missing) > 0:
            return Refused([f"{team.name} has no speaker for: {', '.join(missing)}."])

        first = gave[Speech.FIRST]
        second = gave[Speech.SECOND]
        third = gave[Speech.THIRD]
        try:
            return wsdc.TeamSpeakers(
                announced=(
                    in_place_of.get(Speech.FIRST, first),
                    in_place_of.get(Speech.SECOND, second),
                    in_place_of.get(Speech.THIRD, third),
                ),
                substantive=(first, second, third),
                reply=gave[Speech.REPLY],
            )
        except wsdc.TabbitRepeatedSpeakerError:
            reason = (
                f"{team.name} has the same speaker for two main speeches. For the one "
                "that they gave as a substitute, choose whose place they took."
            )
        except wsdc.TabbitSpeakerNotAnnouncedError:
            reason = (
                f"{team.name} can only have a substitute speech or a reply from one of "
                "its three speakers in this debate."
            )
        return Refused([reason])


def _keep_speakers(
    chosen: Mapping[Speech, Choice],
    team: TeamDetails,
) -> dict[Speech, int]:
    return {
        speech: choice
        for speech, choice in chosen.items()
        if choice != "" and choice in team.speaker_ids
    }


@final
class DraftBallot(BaseModel):
    """A judge's ballot, which has each mark as it was typed, by the ID of the team."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    is_absent: bool = False
    marks: dict[PositiveInt64, dict[Speech, dict[Component, str]]] = {}

    @classmethod
    def from_domain(cls, ballot: wsdc.JudgeBallot, team_ids: wsdc.Sides[int]) -> Self:
        return cls(
            marks={
                team_ids.of(side): _type_marks(marks)
                for side, marks in ballot.marks.by_side().items()
            },
        )

    @property
    def is_blank(self) -> bool:
        return all(
            mark == ""
            for speeches in self.marks.values()
            for marks in speeches.values()
            for mark in marks.values()
        )

    def check(self, judge_name: str, debate: DebateDetails) -> CheckedBallot:
        speeches = {
            team.id: {
                speech: _check_speech(speech, self.typed(team.id, speech))
                for speech in Speech
            }
            for team in debate.teams.values()
        }
        team_marks = {}
        for team_id, of_team in speeches.items():
            match list(of_team.values()):
                case [
                    wsdc.SubstantiveMarks() as first,
                    wsdc.SubstantiveMarks() as second,
                    wsdc.SubstantiveMarks() as third,
                    wsdc.ReplyMarks() as reply,
                ]:
                    team_marks[team_id] = wsdc.TeamMarks((first, second, third), reply)
                case _:
                    pass

        reasons = [
            f"{judge_name}, {team.name}, {speech.label}: {checked.reason}."
            for team in debate.teams.values()
            for speech, checked in speeches[team.id].items()
            if isinstance(checked, RefusedSpeech)
        ]
        if self.is_blank:
            outcome = Refused([f"The ballot of {judge_name} is blank."])
        elif len(reasons) > 0:
            outcome = Refused(reasons)
        else:
            try:
                outcome = wsdc.JudgeBallot(_by_side(debate, team_marks))
            except wsdc.TabbitTiedBallotError:
                reason = f"{judge_name} gives both teams the same total."
                outcome = Refused([reason])
        return CheckedBallot(
            has_every_mark=all(
                component.can_be_blank or component in self.typed(team.id, speech)
                for team in debate.teams.values()
                for speech in Speech
                for component in speech.mark_ranges
            ),
            speeches=speeches,
            team_marks=team_marks,
            outcome=outcome,
        )

    def typed(self, team_id: int, speech: Speech) -> dict[Component, str]:
        """Give the marks for a speech that are not blank."""
        marks = self.marks.get(team_id, {}).get(speech, {})
        return {component: mark for component, mark in marks.items() if mark != ""}


def _type_marks(marks: wsdc.TeamMarks) -> dict[Speech, dict[Component, str]]:
    speeches = zip(Speech, [*marks.substantive, marks.reply], strict=True)
    return {speech: _type_speech(of_speech) for speech, of_speech in speeches}


def _type_speech(
    marks: wsdc.SubstantiveMarks | wsdc.ReplyMarks,
) -> dict[Component, str]:
    return {Component(name): f"{mark:g}" for name, mark in asdict(marks).items()}


def describe_speech(checked: CheckedSpeech) -> str:
    match checked:
        case wsdc.SubstantiveMarks() | wsdc.ReplyMarks():
            marks = _type_speech(checked).items()
            return ", ".join(f"{component.label} {mark}" for component, mark in marks)
        case RefusedSpeech(reason=reason):
            return reason
        case _:  # pragma: no cover
            assert_never(checked)


def _check_speech(speech: Speech, typed: Mapping[Component, str]) -> CheckedSpeech:
    ranges = speech.mark_ranges
    if len(typed) == 0:
        return RefusedSpeech(ranges.keys(), "no marks")

    marks = {}
    faults = {}
    for component, allowed in ranges.items():
        if component in typed:
            mark = _read_mark(typed[component], allowed)
            if mark is NotAllowed:
                faults[component] = (
                    f'{component.label} is "{typed[component]}", not '
                    f"{allowed.lowest} to {allowed.highest} in steps of 0.5"
                )
            else:
                marks[component.value] = mark
        elif component.can_be_blank:
            marks[component.value] = Fraction()
        else:
            faults[component] = f"{component.label} is missing"
    if len(faults) > 0:
        return RefusedSpeech(faults.keys(), ", ".join(faults.values()))

    kind = wsdc.ReplyMarks if speech is Speech.REPLY else wsdc.SubstantiveMarks
    try:
        return kind(**marks)
    except wsdc.TabbitSpeechTotalError:
        total = sum(marks.values())
        allowed = wsdc.SubstantiveMarks.total_range
        reason = f"adds up to {total:g}, not {allowed.lowest} to {allowed.highest}"
        return RefusedSpeech(ranges.keys(), reason)


def _read_mark(typed: str, allowed: wsdc.MarkRange) -> Fraction | NotAllowed:
    """Read a mark. Some keyboards for numbers have a decimal comma and no point."""
    try:
        mark = Fraction(float(typed.replace(",", ".")))
    except ValueError, OverflowError:
        return NotAllowed
    return mark if allowed.allows(mark) else NotAllowed


def _by_side[T](debate: DebateDetails, by_team: Mapping[int, T]) -> wsdc.Sides[T]:
    return wsdc.Sides(
        proposition=by_team[debate.teams[wsdc.Side.PROPOSITION].id],
        opposition=by_team[debate.teams[wsdc.Side.OPPOSITION].id],
    )


@final
class DraftPanelDecision(BaseModel):
    """What the fields of the page hold.

    The names say whose they are, such as `ballots.1.marks.2.third.style` for what judge
    1 gave team 2. `sides` has the team that the page showed on each side.
    """

    model_config = ConfigDict(extra="forbid")

    revision: NonNegativeInt64
    sides: dict[wsdc.Side, PositiveInt64]
    senior_judge_id: Choice = ""
    speakers: dict[PositiveInt64, DraftSpeakers] = {}
    ballots: dict[PositiveInt64, DraftBallot] = {}

    @classmethod
    def from_debate(cls, debate: DebateDetails) -> Self:
        """Start a correction of the panel's decision, or its first one."""
        sides = {
            side: debate.teams[side].id for side in wsdc.Side if side in debate.teams
        }
        match debate.result:
            case wsdc.PanelDecision() as decision:
                team_ids = wsdc.Sides.from_mapping(sides)
                ballots: dict[int, DraftBallot] = {
                    judge_id: DraftBallot.from_domain(ballot, team_ids)
                    for judge_id, ballot in decision.by_judge.items()
                }
                for judge_id in decision.absent:
                    ballots[judge_id] = DraftBallot(is_absent=True)
                return cls(
                    revision=debate.revision,
                    sides=sides,
                    senior_judge_id=(
                        ""
                        if decision.senior_judge_id is wsdc.NoSeniorJudge
                        else decision.senior_judge_id
                    ),
                    speakers={
                        team_ids.of(side): DraftSpeakers.from_domain(speakers)
                        for side, speakers in decision.speakers.by_side().items()
                    },
                    ballots=ballots,
                )
            case _:
                return cls(revision=debate.revision, sides=sides)

    def speakers_of(self, team: TeamDetails) -> DraftSpeakers:
        return self.speakers.get(team.id, DraftSpeakers())

    def ballot_of(self, judge: Judge) -> DraftBallot:
        return self.ballots.get(judge.id, DraftBallot())

    def has_same_sides_as(self, debate: DebateDetails) -> bool:
        return self.sides == {side: debate.teams[side].id for side in wsdc.Side}

    def list_judge_changes(
        self,
        debate: DebateDetails,
        judges: JudgesOfResult,
    ) -> list[str]:
        """Say who lost a vote after the page was opened, and who was given one."""
        absent_and_gone = {judge.id for judge in judges.absent_and_gone}
        without_vote = self.ballots.keys() - {judge.id for judge in judges.with_vote}
        changes = []
        for judge_id in sorted(without_vote):
            name = judges.names.get(judge_id, "A judge who was deleted")
            ballot = self.ballots[judge_id]
            if not ballot.is_blank:
                left_out = ballot.check(name, debate).describe(debate)
                changes.append(
                    f"{name} no longer has a vote in this debate, so their ballot is "
                    f"left out: {left_out}.",
                )
            elif judge_id not in absent_and_gone:
                changes.append(f"{name} no longer has a vote in this debate.")
        changes.extend(
            f"{judge.name} was given a vote after you opened the page."
            for judge in judges.with_vote
            if judge.id not in self.ballots
        )
        return changes

    def check(self, debate: DebateDetails, judges: JudgesOfResult) -> CheckedDecision:
        speakers = {
            team.id: self.speakers_of(team).check(team)
            for team in debate.teams.values()
        }
        ballots = {
            judge.id: self.ballot_of(judge).check(judge.name, debate)
            for judge in judges.with_vote
            if not self.ballot_of(judge).is_absent
        }
        return CheckedDecision(
            ballots=ballots,
            speakers=speakers,
            outcome=self._decide(debate, judges, ballots, speakers),
        )

    def _decide(
        self,
        debate: DebateDetails,
        judges: JudgesOfResult,
        ballots: Mapping[int, CheckedBallot],
        speakers: Mapping[int, wsdc.TeamSpeakers | Refused],
    ) -> wsdc.PanelDecision | Refused:
        reasons = []
        by_team = {}
        for team_id, of_team in speakers.items():
            match of_team:
                case wsdc.TeamSpeakers():
                    by_team[team_id] = of_team
                case Refused():
                    reasons.extend(of_team.reasons)
                case _:  # pragma: no cover
                    assert_never(of_team)

        by_judge = {}
        for judge_id, ballot in ballots.items():
            match ballot.outcome:
                case wsdc.JudgeBallot():
                    by_judge[JudgeId(judge_id)] = ballot.outcome
                case Refused():
                    reasons.extend(ballot.outcome.reasons)
                case _:  # pragma: no cover
                    assert_never(ballot.outcome)

        reasons.extend(
            f"{judge.name} is ticked as absent, but has marks."
            for judge in judges.with_vote
            if judge.id not in ballots and not self.ballot_of(judge).is_blank
        )
        if len(ballots) == 0:
            reasons.append("At least one judge has to give a ballot.")
        if self.senior_judge_id == "":
            senior_judge_id = wsdc.NoSeniorJudge
        else:
            senior_judge_id = JudgeId(self.senior_judge_id)
            if senior_judge_id not in ballots:
                reasons.append("The senior judge has to be one who gave a ballot.")
        if len(reasons) > 0:
            return Refused(reasons)

        try:
            return wsdc.PanelDecision(
                speakers=_by_side(debate, by_team),
                by_judge=frozendict(by_judge),
                absent=frozenset(
                    JudgeId(judge.id)
                    for judge in [*judges.with_vote, *judges.absent_and_gone]
                    if self.ballot_of(judge).is_absent
                ),
                senior_judge_id=senior_judge_id,
            )
        except wsdc.TabbitNoSeniorJudgeError:
            reason = (
                "The ballots are evenly split, so choose the senior judge. The chief "
                "adjudicator names them before anybody gives a ballot."
            )
            return Refused([reason])


@final
class WalkoverForm(BaseModel):
    """The teams that were ticked as absent. A browser sends no field for the others."""

    model_config = ConfigDict(extra="forbid")

    revision: NonNegativeInt64
    absent: list[PositiveInt64] = []
