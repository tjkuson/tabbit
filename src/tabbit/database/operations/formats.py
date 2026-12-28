"""What each format does in its own way, for the other operations to call."""

from collections.abc import Collection
from collections.abc import Sequence
from typing import Protocol
from typing import assert_never

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.base import ExecutableOption

from tabbit.database import models
from tabbit.database.operations import british_parliamentary
from tabbit.database.operations import wsdc
from tabbit.database.schemas.standings import SpeakerStanding
from tabbit.database.schemas.standings import TeamStanding
from tabbit.database.schemas.team import Team
from tabbit.debating import debates
from tabbit.debating.formats import Format
from tabbit.debating.rounds import DrawSchedule


class FormatOperations(Protocol):
    """The functions that the module for a format has."""

    def loading_results(self) -> list[ExecutableOption]:
        """Load what the format's results are made of along with a debate."""

    def to_preliminary(
        self,
        debate_model: models.Debate,
        schedule: DrawSchedule,
    ) -> debates.PreliminaryDebate:
        """Convert a preliminary debate that was loaded with its result.

        How its tournament draws the rounds can decide what a forfeit is worth.
        """

    def to_elimination(
        self,
        debate_model: models.Debate,
        break_debate: models.BreakDebate,
    ) -> debates.EliminationDebate:
        """Convert an elimination debate that was loaded with its result."""

    async def get_draw_schedule(
        self,
        session: AsyncSession,
        tournament_id: int,
    ) -> DrawSchedule: ...

    async def draw_preliminary_round(
        self,
        session: AsyncSession,
        round_model: models.Round,
        teams: Collection[Team],
        available_ids: Collection[int],
    ) -> Sequence[debates.PreliminaryDebate]:
        """Draw a round for the teams that are available, out of all of them.

        Raises:
            TabbitDrawnInAdvanceError: If the preliminary rounds are drawn in advance.
        """

    def positions_for_elimination(
        self, team_ids: Sequence[int]
    ) -> debates.TeamPositions:
        """Give the teams of an elimination debate their positions, best place first."""

    async def rank_teams(
        self,
        session: AsyncSession,
        tournament_id: int,
        team_ids: Collection[int],
    ) -> Sequence[TeamStanding]:
        """Rank teams on their preliminary rounds, from the best."""

    async def rank_speakers(
        self,
        session: AsyncSession,
        tournament_id: int,
        speaker_ids: Collection[int],
    ) -> Sequence[SpeakerStanding]:
        """Rank speakers on their preliminary rounds, from the best."""

    async def list_speakers_in_results(
        self,
        session: AsyncSession,
        team_id: int,
    ) -> set[int]:
        """List a team's speakers whom a result names."""


def operations_of(format_: Format) -> FormatOperations:
    match format_:
        case Format.BRITISH_PARLIAMENTARY:
            return british_parliamentary
        case Format.WSDC:
            return wsdc
        case _:  # pragma: no cover
            assert_never(format_)
