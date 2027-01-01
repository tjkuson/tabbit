"""What was typed on the page for the result of an Australs debate."""

from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import PanelBallots
from tabbit.debating.formats.australs import BallotSet
from tabbit.debating.formats.australs import EliminationDebate
from tabbit.debating.formats.australs import IronPersonPermission
from tabbit.debating.formats.australs import MarkingScale
from tabbit.debating.formats.australs import NotIronPerson
from tabbit.debating.formats.australs import PreliminaryDebate
from tabbit.debating.formats.australs import Side
from tabbit.debating.formats.australs import TabbitIronPersonPermissionError
from tabbit.debating.formats.australs import TabbitReplySpeakerError
from tabbit.debating.formats.australs import TabbitTooManySpeechesError
from tabbit.debating.formats.australs import TeamMarks
from tabbit.debating.formats.australs import TeamSpeakers
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import ByPosition
from tabbit.debating.roster import NoChair
from tabbit.debating.speeches import Speech
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.results.ballots import Choice
from tabbit.http.views.results.ballots import NotAllowed
from tabbit.http.views.results.ballots import describe_ballot
from tabbit.http.views.results.ballots import keep_speakers
from tabbit.http.views.results.ballots import list_judge_changes
from tabbit.http.views.results.ballots import read_ballot
from tabbit.http.views.results.ballots import read_mark
from tabbit.http.views.results.typed_results import Refused

type DrawnDebate = PreliminaryDebate | EliminationDebate


@final
@dataclass(frozen=True, slots=True)
class JudgesOfResult:
    """The judges with a vote, from the chair down.

    `names` has every judge in the tournament, by ID.
    """

    with_vote: Sequence[Judge]
    names: Mapping[int, str]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedBallot:
    """What a ballot comes to so far. `team_marks` has the teams with all of theirs."""

    has_every_mark: bool
    team_marks: Mapping[int, TeamMarks]
    outcome: JudgeBallot[Side, TeamMarks] | Refused

    def describe(self, debate: DebateDetails) -> str:
        return describe_ballot(debate, self.team_marks, self.outcome)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedDecision:
    """What the page comes to so far."""

    ballots: Mapping[int, CheckedBallot]
    outcome: BallotSet | Refused

    def explain(self) -> list[str]:
        """Say why there is no decision, once the ballots have every mark."""
        has_every_mark = all(ballot.has_every_mark for ballot in self.ballots.values())
        if isinstance(self.outcome, Refused) and has_every_mark:
            return [*self.outcome.reasons]
        else:
            return []


@final
class DraftBallot(BaseModel):
    """A judge's ballot, which has each mark as it was typed, by the ID of the team.

    `vote` has the ID of the team that the judge has written down as the winner.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    vote: Choice = ""
    marks: dict[PositiveInt64, dict[Speech, str]] = {}

    @classmethod
    def from_domain(
        cls,
        ballot: JudgeBallot[Side, TeamMarks],
        team_ids: Mapping[Side, int],
    ) -> Self:
        return cls(
            vote=team_ids[ballot.vote],
            marks={
                team_ids[side]: {
                    speech: f"{mark:g}" for speech, mark in marks.by_speech().items()
                }
                for side, marks in ballot.marks.values.items()
            },
        )

    @property
    def is_blank(self) -> bool:
        return self.vote == "" and all(
            mark == "" for marks in self.marks.values() for mark in marks.values()
        )

    def marks_of(self, team: TeamDetails) -> dict[Speech, str]:
        return self.marks.get(team.id, {})

    def check(
        self,
        judge_name: str,
        debate: DebateDetails,
        marking: MarkingScale,
    ) -> CheckedBallot:
        team_marks = {}
        missing = []
        reasons = []
        for team in debate.teams.values():
            marks = {}
            for speech in Speech:
                allowed = marking.range_for(speech.kind)
                typed = self.marks_of(team).get(speech, "")
                mark = read_mark(typed, allowed)
                where = f"{judge_name}, {team.name}, {speech.label}"
                if mark is not NotAllowed:
                    marks[speech] = mark
                elif typed == "":
                    missing.append(speech)
                    reasons.append(f"{where}: no mark, not {allowed}.")
                else:
                    reasons.append(f'{where}: "{typed}", not {allowed}.')
            if len(marks) == len(Speech):
                team_marks[team.id] = TeamMarks(
                    substantive=(
                        marks[Speech.FIRST],
                        marks[Speech.SECOND],
                        marks[Speech.THIRD],
                    ),
                    reply=marks[Speech.REPLY],
                )
        if len(reasons) > 0:
            outcome = Refused(reasons)
        else:
            by_side = {side: team_marks[debate.teams[side].id] for side in Side}
            outcome = read_ballot(
                judge_name,
                debate,
                self.vote,
                ByPosition(Side, frozendict(by_side)),
            )
        return CheckedBallot(
            has_every_mark=len(missing) == 0,
            team_marks=team_marks,
            outcome=outcome,
        )


@final
class DraftDecision(BaseModel):
    """What the fields of the page hold.

    The names say whose they are, such as `ballots.1.marks.2.third` for what judge 1
    gave the third speech of team 2. `sides` has the team that the page showed on each
    side.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: NonNegativeInt64
    sides: dict[Side, PositiveInt64]
    speakers: dict[PositiveInt64, dict[Speech, Choice]] = {}
    iron_person: dict[PositiveInt64, IronPersonPermission | Literal[""]] = {}
    ballots: dict[PositiveInt64, DraftBallot] = {}

    @classmethod
    def from_debate(cls, debate: DebateDetails) -> Self:
        """Start a correction of the panel's decision, or its first one."""
        sides = {side: debate.teams[side].id for side in Side}
        match debate.result:
            case BallotSet(speakers=speakers, ballots=ballots):
                return cls(
                    revision=debate.revision,
                    sides=sides,
                    speakers={
                        sides[side]: {**of_team.by_speech()}
                        for side, of_team in speakers.values.items()
                    },
                    iron_person={
                        sides[side]: of_team.iron_person
                        for side, of_team in speakers.values.items()
                        if of_team.iron_person is not NotIronPerson
                    },
                    ballots={
                        judge_id: DraftBallot.from_domain(ballot, sides)
                        for judge_id, ballot in ballots.by_judge.items()
                    },
                )
            case _:
                return cls(revision=debate.revision, sides=sides)

    def speakers_of(self, team: TeamDetails) -> dict[Speech, Choice]:
        return self.speakers.get(team.id, {})

    def iron_person_of(
        self,
        team: TeamDetails,
    ) -> IronPersonPermission | NotIronPerson:
        permission = self.iron_person.get(team.id, "")
        return NotIronPerson if permission == "" else permission

    def ballot_of(self, judge: Judge) -> DraftBallot:
        return self.ballots.get(judge.id, DraftBallot())

    def has_same_sides_as(self, debate: DebateDetails) -> bool:
        return self.sides == {side: debate.teams[side].id for side in Side}

    def list_judge_changes(
        self,
        debate: DebateDetails,
        judges: JudgesOfResult,
        marking: MarkingScale,
    ) -> list[str]:
        """Say who lost a vote after the page was opened, and who was given one."""
        typed: dict[int, str | None] = {}
        for judge_id, ballot in self.ballots.items():
            if ballot.is_blank:
                typed[judge_id] = None
            else:
                name = judges.names.get(judge_id, "")
                typed[judge_id] = ballot.check(name, debate, marking).describe(debate)
        return list_judge_changes(typed, judges.with_vote, judges.names)

    def check(
        self,
        debate: DebateDetails,
        drawn: DrawnDebate,
        judges: JudgesOfResult,
    ) -> CheckedDecision:
        ballots = {
            judge.id: self.ballot_of(judge).check(judge.name, debate, drawn.marking)
            for judge in judges.with_vote
        }
        return CheckedDecision(
            ballots=ballots,
            outcome=self._decide(debate, drawn, ballots),
        )

    def _decide(
        self,
        debate: DebateDetails,
        drawn: DrawnDebate,
        ballots: Mapping[int, CheckedBallot],
    ) -> BallotSet | Refused:
        """Give what the panel handed in, or what has to be put right first."""
        reasons = []
        speakers = {}
        for side in Side:
            of_team = self._check_speakers(debate.teams[side], drawn)
            if isinstance(of_team, Refused):
                reasons.extend(of_team.reasons)
            else:
                speakers[side] = of_team

        by_judge = {}
        for judge_id, ballot in ballots.items():
            if isinstance(ballot.outcome, Refused):
                reasons.extend(ballot.outcome.reasons)
            else:
                by_judge[JudgeId(judge_id)] = ballot.outcome

        if len(ballots) == 0:
            reasons.append("At least one judge has to give a ballot.")
        if len(reasons) > 0:
            return Refused(reasons)

        panel = PanelBallots(frozendict(by_judge))
        if panel.are_votes_level and debate.roster.find_chair() is NoChair:
            return Refused(["The votes are level, and nobody is in the chair."])
        return BallotSet(
            speakers=ByPosition(Side, frozendict(speakers)),
            ballots=panel,
        )

    def _check_speakers(
        self,
        team: TeamDetails,
        drawn: DrawnDebate,
    ) -> TeamSpeakers | Refused:
        gave = keep_speakers(self.speakers_of(team), team)
        missing = [speech.label for speech in Speech if speech not in gave]
        if len(missing) > 0:
            return Refused([f"{team.name} has no speaker for: {', '.join(missing)}."])

        is_elimination = isinstance(drawn, EliminationDebate)
        try:
            return TeamSpeakers(
                substantive=(
                    gave[Speech.FIRST],
                    gave[Speech.SECOND],
                    gave[Speech.THIRD],
                ),
                reply=gave[Speech.REPLY],
                iron_person=(
                    NotIronPerson if is_elimination else self.iron_person_of(team)
                ),
            )
        except TabbitReplySpeakerError:
            reason = (
                f"The first or second speaker of {team.name} gives the reply, unless "
                "they also gave the third speech."
            )
            return Refused([reason])
        except TabbitTooManySpeechesError:
            return Refused([f"{team.name} has a speaker with more than two speeches."])
        except TabbitIronPersonPermissionError:
            if is_elimination:
                reason = f"{team.name} needs three speakers in an elimination round."
            elif self.iron_person_of(team) is NotIronPerson:
                reason = (
                    f"One speaker of {team.name} gives two main speeches. If that is "
                    "right, choose whether the team had permission to be iron-person."
                )
            else:
                reason = (
                    f"{team.name} is not iron-person, as its main speeches are by "
                    "three speakers."
                )
            return Refused([reason])
