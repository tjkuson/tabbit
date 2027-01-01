"""What sets the format of a tournament apart from the others."""

import enum
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating.elimination import BracketKind
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.panel_sizes import PanelSizes
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.rounds import Preparation
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import RoundKind
from tabbit.debating.teams import SeedingGroup
from tabbit.exceptions import TabbitError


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
class DecidedBy(enum.Enum):
    """What gives the teams in an elimination debate their positions."""

    LOT = "lot"
    TOSS = "toss"


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class FormatRules[Position: enum.Enum]:
    """The rules of a format that other parts of Tabbit go by.

    A team can have more members than `speakers_per_team`, which is how many of them
    speak in a debate. If `has_forfeits`, a debate that is already drawn stays when one
    of its teams withdraws from the tournament.
    """

    name: str
    positions: type[Position]
    elimination_positions_by: DecidedBy
    speakers_per_team: int
    has_replies: bool
    chair_settles_level_votes: bool
    panel_sizes: PanelSizes
    bracket_kind: BracketKind
    usual_smallest_panel: int
    preparation: NoPreparedRounds | PreparedRounds
    has_seeded_rounds: bool
    has_forfeits: bool
    usual_feedback: FeedbackExpectations

    @property
    def teams_per_debate(self) -> int:
        return len(self.positions)

    @property
    def has_prepared_rounds(self) -> bool:
        return isinstance(self.preparation, PreparedRounds)

    def has_toss(self, kind: RoundKind) -> bool:
        """Say whether a toss decides the sides, which the draw does otherwise."""
        is_elimination = kind == RoundKind.ELIMINATION
        return is_elimination and self.elimination_positions_by == DecidedBy.TOSS

    def positions_drawn(self, kind: RoundKind) -> type[Position | BracketPlace]:
        return BracketPlace if self.has_toss(kind) else self.positions

    def positions_announced(self, kind: RoundKind) -> list[Position | BracketPlace]:
        """List what people can be told that a team has, before or after any toss."""
        return [*dict.fromkeys([*self.positions_drawn(kind), *self.positions])]

    def place_in_elimination(
        self,
        team_ids: Sequence[int],
        rng: random.Random,
    ) -> TeamPositions[Position] | TeamPositions[BracketPlace]:
        """Give the teams of an elimination debate what the draw decides for them.

        The teams are in the order of their places in the bracket.
        """
        match self.elimination_positions_by:
            case DecidedBy.LOT:
                return TeamPositions.by_lot(self.positions, team_ids, rng)
            case DecidedBy.TOSS:
                return TeamPositions.in_order(BracketPlace, team_ids)
            case _:  # pragma: no cover
                assert_never(self.elimination_positions_by)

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
