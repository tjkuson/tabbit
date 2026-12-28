import enum
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating import british_parliamentary
from tabbit.debating import wsdc
from tabbit.debating.debates import AnyPosition
from tabbit.debating.elimination import BracketKind
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.panel_sizes import PanelSizes
from tabbit.debating.positions import BracketPlace
from tabbit.debating.results import ResultKind
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import RoundKind
from tabbit.debating.teams import SeedingGroup
from tabbit.exceptions import TabbitError

type Regulations = british_parliamentary.Regulations | wsdc.Regulations


@final
class TabbitNoPreparedRoundsError(TabbitError):
    pass


@final
class TabbitNoSeededRoundsError(TabbitError):
    pass


@final
class TabbitNoRepliesError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True)
class NoPreparedRounds:
    """Every motion is new to the teams."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PreparedRounds:
    """Which rounds are prepared if the tournament does not choose others."""

    first_preliminary: int
    is_final_prepared: bool

    def usual(
        self,
        kind: RoundKind,
        *,
        rounds_before: int,
        is_final: bool,
    ) -> Preparation:
        match kind:
            case RoundKind.PRELIMINARY:
                is_prepared = rounds_before < self.first_preliminary
            case RoundKind.ELIMINATION:
                is_prepared = is_final and self.is_final_prepared
            case _:  # pragma: no cover
                assert_never(kind)
        return Preparation.PREPARED if is_prepared else Preparation.IMPROMPTU


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class FormatRules:
    """What sets a format apart from the others.

    The draw for an elimination round gives teams `elimination_positions`, which are
    different if a toss decides who has which side. A team can have more members than
    `speakers_per_team`, which is how many of them speak in a debate. If
    `has_forfeits`, a debate that is already drawn stays when one of its teams
    withdraws from the tournament.
    """

    name: str
    positions: type[AnyPosition]
    elimination_positions: type[AnyPosition]
    speakers_per_team: int
    has_replies: bool
    panel_sizes: PanelSizes
    preliminary_results: Sequence[ResultKind]
    elimination_results: Sequence[ResultKind]
    bracket_kind: BracketKind
    usual_smallest_panel: int
    preparation: NoPreparedRounds | PreparedRounds
    has_seeded_rounds: bool
    has_forfeits: bool
    usual_feedback: FeedbackExpectations
    usual_regulations: Regulations

    @property
    def teams_per_debate(self) -> int:
        return len(self.positions)

    @property
    def has_prepared_rounds(self) -> bool:
        return isinstance(self.preparation, PreparedRounds)

    def positions_drawn(self, kind: RoundKind) -> type[AnyPosition]:
        match kind:
            case RoundKind.PRELIMINARY:
                return self.positions
            case RoundKind.ELIMINATION:
                return self.elimination_positions
            case _:  # pragma: no cover
                assert_never(kind)

    def positions_announced(self, kind: RoundKind) -> list[AnyPosition]:
        """List what people can be told that a team has, before or after any toss."""
        return [*dict.fromkeys([*self.positions_drawn(kind), *self.positions])]

    def has_toss(self, kind: RoundKind) -> bool:
        """Say whether a toss decides the sides, which the draw does otherwise."""
        return self.positions_drawn(kind) is BracketPlace

    def results_taken(self, kind: RoundKind) -> Sequence[ResultKind]:
        match kind:
            case RoundKind.PRELIMINARY:
                return self.preliminary_results
            case RoundKind.ELIMINATION:
                return self.elimination_results
            case _:  # pragma: no cover
                assert_never(kind)

    def preparation_of(
        self,
        choice: PreparationChoice,
        kind: RoundKind,
        *,
        rounds_before: int,
        is_final: bool,
    ) -> Preparation:
        match choice:
            case PreparationChoice.PREPARED:
                return Preparation.PREPARED
            case PreparationChoice.IMPROMPTU:
                return Preparation.IMPROMPTU
            case PreparationChoice.USUAL:
                match self.preparation:
                    case NoPreparedRounds():
                        return Preparation.IMPROMPTU
                    case PreparedRounds():
                        return self.preparation.usual(
                            kind,
                            rounds_before=rounds_before,
                            is_final=is_final,
                        )
                    case _:  # pragma: no cover
                        assert_never(self.preparation)
            case _:  # pragma: no cover
                assert_never(choice)

    def check_preparation(self, choice: PreparationChoice) -> None:
        if choice == PreparationChoice.PREPARED and not self.has_prepared_rounds:
            raise TabbitNoPreparedRoundsError

    def check_seeding_group(self, group: SeedingGroup) -> None:
        if group != SeedingGroup.UNSEEDED and not self.has_seeded_rounds:
            raise TabbitNoSeededRoundsError


@final
class Format(enum.Enum):
    BRITISH_PARLIAMENTARY = "british_parliamentary"
    WSDC = "wsdc"

    @property
    def rules(self) -> FormatRules:
        match self:
            case Format.BRITISH_PARLIAMENTARY:
                return FormatRules(
                    name="British Parliamentary",
                    positions=british_parliamentary.Position,
                    elimination_positions=british_parliamentary.Position,
                    speakers_per_team=2,
                    has_replies=False,
                    panel_sizes=PanelSizes.ANY,
                    preliminary_results=[ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY],
                    elimination_results=[ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION],
                    bracket_kind=BracketKind.TWO_OF_FOUR,
                    usual_smallest_panel=1,
                    preparation=NoPreparedRounds(),
                    has_seeded_rounds=False,
                    has_forfeits=False,
                    usual_feedback=FeedbackExpectations.wudc(),
                    usual_regulations=british_parliamentary.Regulations(),
                )
            case Format.WSDC:
                return FormatRules(
                    name="WSDC",
                    positions=wsdc.Side,
                    elimination_positions=BracketPlace,
                    speakers_per_team=3,
                    has_replies=True,
                    panel_sizes=PanelSizes.ODD,
                    preliminary_results=[
                        ResultKind.WSDC_PANEL_DECISION,
                        ResultKind.WSDC_WALKOVER,
                    ],
                    elimination_results=[
                        ResultKind.WSDC_PANEL_DECISION,
                        ResultKind.WSDC_WALKOVER,
                    ],
                    bracket_kind=BracketKind.ONE_OF_TWO,
                    usual_smallest_panel=3,
                    preparation=PreparedRounds(
                        first_preliminary=2,
                        is_final_prepared=True,
                    ),
                    has_seeded_rounds=True,
                    has_forfeits=True,
                    usual_feedback=FeedbackExpectations.wsdc(),
                    usual_regulations=wsdc.Regulations.usual(),
                )
            case _:  # pragma: no cover
                assert_never(self)
