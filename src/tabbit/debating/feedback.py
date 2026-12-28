import enum
from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import replace
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError


@final
class TabbitDebateHasFeedbackError(TabbitError):
    pass


@final
class Expectation(enum.Enum):
    """Whether a kind of feedback is owed, taken if it is given, or not taken at all."""

    EXPECTED = "expected"
    ACCEPTED = "accepted"
    NOT_TAKEN = "not_taken"


@final
@dataclass(frozen=True, slots=True)
class FromTeam:
    team_id: int


@final
@dataclass(frozen=True, slots=True)
class FromJudge:
    judge_id: JudgeId


type Giver = FromTeam | FromJudge


@final
@dataclass(frozen=True, slots=True)
class Path:
    giver: Giver
    judge_id: JudgeId


@final
@dataclass(frozen=True, slots=True)
class OwedByTeam:
    """A team's feedback on a judge who delivered the adjudication."""

    team_id: int

    def is_among(self, given: Collection[Path]) -> bool:
        return any(path.giver == FromTeam(self.team_id) for path in given)


@final
@dataclass(frozen=True, slots=True)
class OwedByJudge:
    giver_id: JudgeId
    judge_id: JudgeId

    def is_among(self, given: Collection[Path]) -> bool:
        return Path(FromJudge(self.giver_id), self.judge_id) in given


type Owed = OwedByTeam | OwedByJudge


@final
@dataclass(frozen=True, slots=True)
class Debate:
    """What the rules on feedback need to know about a debate.

    `roles` has every judge on its panel, and `judged_by` leaves out any who did not
    see it through. `is_judged` says whether that panel has decided the debate.
    """

    team_ids: Collection[int]
    roles: Mapping[JudgeId, JudgeRole]
    judged_by: Collection[JudgeId]
    round_kind: RoundKind
    adjudication: Adjudication
    is_judged: bool

    def has(self, giver: Giver) -> bool:
        match giver:
            case FromTeam(team_id=team_id):
                return team_id in self.team_ids
            case FromJudge(judge_id=giver_id):
                return giver_id in self.roles
            case _:  # pragma: no cover
                assert_never(giver)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class FeedbackExpectations:
    """Who gives feedback on whom in a tournament.

    Teams give it on a judge who delivered the adjudication. Judges give it by
    their role and the role of the judge whom it is on.
    """

    from_teams: Expectation
    chair_on_panellist: Expectation
    chair_on_trainee: Expectation
    panellist_on_chair: Expectation
    panellist_on_panellist: Expectation
    panellist_on_trainee: Expectation
    trainee_on_chair: Expectation
    trainee_on_panellist: Expectation
    trainee_on_trainee: Expectation

    @classmethod
    def wudc(cls) -> Self:
        """Give the expectations of the WUDC Debating and Judging Manual."""
        return cls(
            from_teams=Expectation.EXPECTED,
            chair_on_panellist=Expectation.EXPECTED,
            chair_on_trainee=Expectation.EXPECTED,
            panellist_on_chair=Expectation.EXPECTED,
            panellist_on_panellist=Expectation.NOT_TAKEN,
            panellist_on_trainee=Expectation.NOT_TAKEN,
            trainee_on_chair=Expectation.EXPECTED,
            trainee_on_panellist=Expectation.NOT_TAKEN,
            trainee_on_trainee=Expectation.NOT_TAKEN,
        )

    @classmethod
    def not_from_trainees(cls) -> Self:
        """Give the expectations of the Australs Debating and Judging Manual.

        They are the usual ones wherever trainees only watch.
        """
        return replace(cls.wudc(), trainee_on_chair=Expectation.NOT_TAKEN)

    def for_path(self, path: Path, debate: Debate) -> Expectation:
        """Say whether feedback is taken, which it is only on and from who judged."""
        if path.judge_id not in debate.judged_by:
            return Expectation.NOT_TAKEN
        judge_role = debate.roles[path.judge_id]
        match path.giver:
            case FromTeam():
                return self.team_on_judge(judge_role, debate.adjudication)
            case FromJudge(judge_id=giver_id) if (
                giver_id == path.judge_id or giver_id not in debate.judged_by
            ):
                return Expectation.NOT_TAKEN
            case FromJudge(judge_id=giver_id):
                return self.judge_on_judge(debate.roles[giver_id], judge_role)
            case _:  # pragma: no cover
                assert_never(path.giver)

    def team_on_judge(
        self,
        judge_role: JudgeRole,
        adjudication: Adjudication,
    ) -> Expectation:
        """Say whether a team's feedback on a judge of its debate is taken.

        Only a judge with a vote delivers the adjudication, and teams hear none in a
        closed round.
        """
        is_delivered = judge_role.has_vote and adjudication == Adjudication.OPEN
        return self.from_teams if is_delivered else Expectation.NOT_TAKEN

    def judge_on_judge(
        self,
        giver_role: JudgeRole,
        judge_role: JudgeRole,
    ) -> Expectation:
        match giver_role, judge_role:
            case JudgeRole.CHAIR, JudgeRole.CHAIR:
                return Expectation.NOT_TAKEN
            case JudgeRole.CHAIR, JudgeRole.PANELLIST:
                return self.chair_on_panellist
            case JudgeRole.CHAIR, JudgeRole.TRAINEE:
                return self.chair_on_trainee
            case JudgeRole.PANELLIST, JudgeRole.CHAIR:
                return self.panellist_on_chair
            case JudgeRole.PANELLIST, JudgeRole.PANELLIST:
                return self.panellist_on_panellist
            case JudgeRole.PANELLIST, JudgeRole.TRAINEE:
                return self.panellist_on_trainee
            case JudgeRole.TRAINEE, JudgeRole.CHAIR:
                return self.trainee_on_chair
            case JudgeRole.TRAINEE, JudgeRole.PANELLIST:
                return self.trainee_on_panellist
            case JudgeRole.TRAINEE, JudgeRole.TRAINEE:
                return self.trainee_on_trainee
            case unmatched:  # pragma: no cover
                assert_never(unmatched)

    def taken(self, debate: Debate) -> list[Path]:
        """List the feedback that is taken in a debate, from teams and then judges."""
        team_givers = [FromTeam(team_id) for team_id in sorted(debate.team_ids)]
        judge_givers = [FromJudge(judge_id) for judge_id in sorted(debate.roles)]
        return [
            Path(giver, judge_id)
            for giver in [*team_givers, *judge_givers]
            for judge_id in sorted(debate.roles)
            if self.for_path(Path(giver, judge_id), debate) != Expectation.NOT_TAKEN
        ]

    def missing(self, debate: Debate, given: Collection[Path]) -> list[Owed]:
        """List the feedback that is owed for a debate and has not been given.

        Feedback that the tournament does not take settles none of it.
        """
        taken = [
            path
            for path in given
            if self.for_path(path, debate) != Expectation.NOT_TAKEN
        ]
        return [owed for owed in self.owed(debate) if not owed.is_among(taken)]

    def owed(self, debate: Debate) -> list[Owed]:
        """List the feedback owed for a debate, by its teams and then by its judges.

        A team owes one piece, on any judge whom its feedback is expected on. None
        is owed unless a panel has decided the debate, or in an elimination round.
        """
        if debate.round_kind != RoundKind.PRELIMINARY or not debate.is_judged:
            return []

        return [*self._owed_by_teams(debate), *self._owed_by_judges(debate)]

    def _owed_by_teams(self, debate: Debate) -> list[OwedByTeam]:
        return [
            OwedByTeam(team_id)
            for team_id in sorted(debate.team_ids)
            if any(
                self.for_path(Path(FromTeam(team_id), judge_id), debate)
                == Expectation.EXPECTED
                for judge_id in debate.judged_by
            )
        ]

    def _owed_by_judges(self, debate: Debate) -> list[OwedByJudge]:
        return [
            OwedByJudge(giver_id=giver_id, judge_id=judge_id)
            for giver_id in sorted(debate.judged_by)
            for judge_id in sorted(debate.judged_by)
            if self.for_path(Path(FromJudge(giver_id), judge_id), debate)
            == Expectation.EXPECTED
        ]
