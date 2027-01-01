"""The formats of debating that a tournament can have.

Each has a package with the same parts, built from what the formats share in the modules
beside this one. Only this module knows every format, so no format may depend on it, or
on anything that does.
"""

import enum
import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Protocol
from typing import assert_never
from typing import final

from tabbit.debating import positions
from tabbit.debating.breaks import BreaksEarlier
from tabbit.debating.breaks import Contender
from tabbit.debating.breaks import Excluded
from tabbit.debating.breaks import Withdrew
from tabbit.debating.format_rules import FormatRules
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.positions import BracketPlace
from tabbit.debating.results import TabbitResultError
from tabbit.debating.roster import Roster
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.standings import SpeakerStanding
from tabbit.debating.standings import TeamStanding
from tabbit.debating.teams import Entrant

type AnyFormatRules = (
    FormatRules[british_parliamentary.Position]
    | FormatRules[wsdc.Side]
    | FormatRules[australs.Side]
)


@final
class TabbitResultKindError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("The result is not of the kind that the debate takes.")


@final
class Ballots(enum.Enum):
    """Who gives a ballot. Nobody does if a panel did not decide the debate."""

    NOBODY = "nobody"
    WHOLE_PANEL = "whole_panel"
    EACH_JUDGE = "each_judge"


@final
class ResultKind(enum.Enum):
    BRITISH_PARLIAMENTARY_PRELIMINARY = "british_parliamentary_preliminary"
    BRITISH_PARLIAMENTARY_ELIMINATION = "british_parliamentary_elimination"
    WSDC_PANEL_DECISION = "wsdc_panel_decision"
    WSDC_WALKOVER = "wsdc_walkover"
    AUSTRALS_PANEL_DECISION = "australs_panel_decision"
    RULING = "ruling"

    @property
    def ballots(self) -> Ballots:
        match self:
            case (
                ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY
                | ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION
            ):
                return Ballots.WHOLE_PANEL
            case ResultKind.WSDC_PANEL_DECISION | ResultKind.AUSTRALS_PANEL_DECISION:
                return Ballots.EACH_JUDGE
            case ResultKind.WSDC_WALKOVER | ResultKind.RULING:
                return Ballots.NOBODY
            case _:  # pragma: no cover
                assert_never(self)

    @property
    def is_absence(self) -> bool:
        """Say whether the debate was not held, as a team did not come to it."""
        match self:
            case ResultKind.WSDC_WALKOVER:
                return True
            case (
                ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY
                | ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION
                | ResultKind.WSDC_PANEL_DECISION
                | ResultKind.AUSTRALS_PANEL_DECISION
                | ResultKind.RULING
            ):
                return False
            case _:  # pragma: no cover
                assert_never(self)


@final
class Format(enum.Enum):
    BRITISH_PARLIAMENTARY = "british_parliamentary"
    WSDC = "wsdc"
    AUSTRALS = "australs"

    @property
    def rules(self) -> AnyFormatRules:
        match self:
            case Format.BRITISH_PARLIAMENTARY:
                return british_parliamentary.rules()
            case Format.WSDC:
                return wsdc.rules()
            case Format.AUSTRALS:
                return australs.rules()
            case _:  # pragma: no cover
                assert_never(self)

    @property
    def usual_regulations(self) -> Regulations:
        match self:
            case Format.BRITISH_PARLIAMENTARY:
                return british_parliamentary.Regulations()
            case Format.WSDC:
                return wsdc.Regulations()
            case Format.AUSTRALS:
                return australs.Regulations()
            case _:  # pragma: no cover
                assert_never(self)

    def results_taken(self, kind: RoundKind) -> list[ResultKind]:
        """List the kinds of result that debates take in a round."""
        match self, kind:
            case Format.BRITISH_PARLIAMENTARY, RoundKind.PRELIMINARY:
                own = [ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY]
            case Format.BRITISH_PARLIAMENTARY, RoundKind.ELIMINATION:
                own = [ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION]
            case Format.WSDC, _:
                own = [ResultKind.WSDC_PANEL_DECISION, ResultKind.WSDC_WALKOVER]
            case Format.AUSTRALS, _:
                own = [ResultKind.AUSTRALS_PANEL_DECISION]
            case unmatched:  # pragma: no cover
                assert_never(unmatched)
        return [*own, ResultKind.RULING]


type AnyPosition = (
    british_parliamentary.Position | wsdc.Side | australs.Side | BracketPlace
)

type AnySide = wsdc.Side | australs.Side

type TeamPositions = (
    positions.TeamPositions[british_parliamentary.Position]
    | positions.TeamPositions[wsdc.Side]
    | positions.TeamPositions[australs.Side]
    | positions.TeamPositions[BracketPlace]
)

type PreliminaryDebate = (
    british_parliamentary.PreliminaryDebate
    | wsdc.PreliminaryDebate
    | australs.PreliminaryDebate
)

type DebateBeforeToss = (
    wsdc.EliminationDebateBeforeToss | australs.EliminationDebateBeforeToss
)

type EliminationDebate = (
    british_parliamentary.EliminationDebate
    | wsdc.EliminationDebate
    | australs.EliminationDebate
    | DebateBeforeToss
)

type Debate = PreliminaryDebate | EliminationDebate

type Result = british_parliamentary.Result | wsdc.Result | australs.Result

type Regulations = (
    british_parliamentary.Regulations | wsdc.Regulations | australs.Regulations
)


def kind_of(result: Result) -> ResultKind:
    match result:
        case british_parliamentary.PreliminaryResult():
            return ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY
        case british_parliamentary.EliminationResult():
            return ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION
        case wsdc.PanelDecision():
            return ResultKind.WSDC_PANEL_DECISION
        case wsdc.Walkover():
            return ResultKind.WSDC_WALKOVER
        case australs.BallotSet():
            return ResultKind.AUSTRALS_PANEL_DECISION
        case Ruling():
            return ResultKind.RULING
        case _:  # pragma: no cover
            assert_never(result)


type RuledOut = (
    wsdc.TooManySubstitutes
    | australs.TooManyIronPersonRounds
    | australs.IronPersonWithoutPermission
)

type Prospect = Contender | Excluded | BreaksEarlier | Withdrew | RuledOut


class Tab(Protocol):
    """The preliminary rounds of a tournament, and what its rules make of them."""

    @property
    def entrants(self) -> Mapping[int, Entrant]:
        """Give what the rules need to know about each team, by its ID."""

    def rank_teams(self, contending: Collection[int], /) -> Sequence[TeamStanding]:
        """Rank teams from best to worst, with teams that are level sharing a rank.

        `contending` has the teams that are after the same places, such as those that
        can break in a category. A rule for breaking ties between them does not depend
        on whether some other team is level with them too.
        """

    def rule_out_teams(self) -> Mapping[int, RuledOut]:
        """Give the teams that cannot break, however well they did."""

    def rank_speakers(
        self,
        speaker_ids: Collection[int],
        kind: SpeechKind,
    ) -> Sequence[SpeakerStanding]:
        """Rank these speakers from best to worst on a kind of speech."""

    def draw_round(
        self,
        rounds_before: int,
        available: Collection[int],
        rng: random.Random,
    ) -> Sequence[PreliminaryDebate]:
        """Draw the round that has this many before it, for the teams available.

        Raises:
            TabbitTeamCountError: If some debates would be short of teams.
            TabbitRoundUnfinishedError: If an earlier round has to be finished first.
        """


def decide(debate: Debate, result: Result, roster: Roster) -> Debate:
    """Decide a debate by a result.

    Raises:
        TabbitResultKindError: If the debate does not take results of that kind.
        TabbitResultError: If the result breaks a rule of the format.
        TabbitTeamWithdrewError: If the debate is a forfeit.
        TabbitSidesNotSetError: If a panel is said to have decided the debate before
            the toss for sides.
        TabbitTeamNotInDebateError: If the result names a team that is not in the
            debate.
        TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they spoke
            for.
        TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate is said
            to have given a ballot, or to have been absent when its last result did not
            say so.
        TabbitJudgesWithoutBallotError: If a judge who has a vote is said to have done
            neither.
    """
    match debate:
        case british_parliamentary.PreliminaryDebate():
            if isinstance(result, british_parliamentary.PreliminaryResult | Ruling):
                return debate.decide(result, roster)
        case british_parliamentary.EliminationDebate():
            if isinstance(result, british_parliamentary.EliminationResult | Ruling):
                return debate.decide(result)
        case (
            wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            if isinstance(result, wsdc.PanelDecision | wsdc.Walkover | Ruling):
                return debate.decide(result, roster)
        case (
            australs.PreliminaryDebate()
            | australs.EliminationDebateBeforeToss()
            | australs.EliminationDebate()
        ):
            if isinstance(result, australs.BallotSet | Ruling):
                return debate.decide(result, roster)
        case _:  # pragma: no cover
            assert_never(debate)
    raise TabbitResultKindError
