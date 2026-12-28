"""Drawing every preliminary round of a tournament at once."""

import asyncio
import secrets
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.debate import list_debates_in_rounds
from tabbit.database.operations.draw import check_nothing_entered
from tabbit.database.operations.draw import delete_debates
from tabbit.database.operations.draw import list_available_rooms
from tabbit.database.operations.draw import put_in_rooms
from tabbit.database.operations.draw_schedule import is_drawn_in_advance
from tabbit.database.operations.draw_schedule import record_start
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.rooms import take_first_rooms
from tabbit.debating.rounds import RoundKind
from tabbit.debating.teams import SeedingGroup
from tabbit.exceptions import TabbitError


@final
class TabbitNoDrawInAdvanceError(TabbitError):
    pass


@final
class TabbitNoPreliminaryRoundsError(TabbitError):
    pass


@final
class TabbitTeamsChangeError(TabbitError):
    def __init__(self, team_ids: Collection[int]) -> None:
        super().__init__(f"Teams {sorted(team_ids)} are only in some of the rounds.")
        self.team_ids = team_ids


async def check_preliminary_draw(session: AsyncSession, tournament_id: int) -> None:
    """Check that every preliminary round of a tournament can be drawn at once.

    Raises what `create_preliminary_draw` does.
    """
    await _prepare_draw(session, tournament_id)


async def create_preliminary_draw(
    session: AsyncSession,
    tournament_id: int,
) -> list[DebateDetails]:
    """Draw every preliminary round of a tournament, before any of them is held.

    Raises:
        TabbitNoDrawInAdvanceError: If the tournament draws each round on its own.
        TabbitNoPreliminaryRoundsError: If there are no rounds to draw.
        TabbitRoundDrawnError: If one of the rounds already has debates.
        TabbitTeamsChangeError: If a team is available for only some of the rounds.
        TabbitTeamCountError: If there are too few teams, or an odd number that would
            not all meet.
        TabbitTooManyRoundsError: If some teams would have to meet twice.
        TabbitTeamsUnseededError: If only some of the teams are seeded.
        TabbitRoomShortageError: If a round has fewer available rooms than debates.
    """
    prepared = await _prepare_draw(session, tournament_id)
    await record_start(session, tournament_id)
    rounds = await asyncio.to_thread(
        wsdc.draw_every_round,
        prepared.groups,
        [round_model.preparation for round_model in prepared.round_models],
        secrets.SystemRandom(),
    )
    debate_models = []
    for round_model, debates in zip(prepared.round_models, rounds, strict=True):
        available_rooms = prepared.available_rooms[round_model.id]
        debate_models += put_in_rooms(round_model, debates, available_rooms)
    session.add_all(debate_models)
    await session.flush()
    round_ids = [round_model.id for round_model in prepared.round_models]
    return await list_debates_in_rounds(session, round_ids)


async def _check_is_drawn_in_advance(
    session: AsyncSession,
    tournament_id: int,
) -> None:
    """Check that a tournament is one of those that the draw in this module is for.

    WSDC is the only format with rules for drawing every round at once.
    """
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    regulations = tournament_model.regulations()
    match regulations:
        case wsdc.Regulations() if await is_drawn_in_advance(session, tournament_id):
            return
        case (
            british_parliamentary.Regulations()
            | wsdc.Regulations()
            | australs.Regulations()
        ):
            raise TabbitNoDrawInAdvanceError
        case _:  # pragma: no cover
            assert_never(regulations)


@final
@dataclass(frozen=True, slots=True)
class PreparedDraw:
    round_models: Sequence[models.Round]
    groups: Mapping[int, SeedingGroup]
    available_rooms: Mapping[int, Sequence[int]]


async def _prepare_draw(session: AsyncSession, tournament_id: int) -> PreparedDraw:
    await _check_is_drawn_in_advance(session, tournament_id)
    round_models = await _list_preliminary_rounds(session, tournament_id)
    if len(round_models) == 0:
        raise TabbitNoPreliminaryRoundsError
    if await is_any_round_drawn(session, tournament_id, RoundKind.PRELIMINARY):
        raise TabbitRoundDrawnError

    first, *others = [
        {
            entry.team.id: entry.team.seeding_group
            for entry in await list_team_availability(session, round_model.id)
            if entry.is_available
        }
        for round_model in round_models
    ]
    changing = {
        team_id for groups in others for team_id in first.keys() ^ groups.keys()
    }
    if len(changing) > 0:
        raise TabbitTeamsChangeError(changing)

    wsdc.check_draw_in_advance(first, len(round_models))
    debate_count = len(first) // len(wsdc.Side)
    available_rooms = {
        round_model.id: take_first_rooms(
            debate_count,
            await list_available_rooms(session, round_model.id),
        )
        for round_model in round_models
    }
    return PreparedDraw(round_models, first, available_rooms)


async def check_preliminary_draw_deletion(
    session: AsyncSession,
    tournament_id: int,
) -> None:
    """Check that the debates of every preliminary round can be deleted.

    Raises:
        TabbitNoDrawInAdvanceError: If the tournament draws each round on its own.
        TabbitRoundHasResultsError: If any of the debates has a result.
        TabbitRoundHasJudgesError: If any of the debates has a judge on it.
        TabbitLaterRoundDrawnError: If an elimination round has debates.
    """
    await _check_is_drawn_in_advance(session, tournament_id)
    round_models = await _list_preliminary_rounds(session, tournament_id)
    await check_nothing_entered(
        session, [round_model.id for round_model in round_models]
    )
    if await is_any_round_drawn(session, tournament_id, RoundKind.ELIMINATION):
        raise TabbitLaterRoundDrawnError


async def delete_preliminary_draw(
    session: AsyncSession,
    tournament_id: int,
) -> int | None:
    """Delete the debates of every preliminary round, unless they have none.

    Raises what `check_preliminary_draw_deletion` does.
    """
    await check_preliminary_draw_deletion(session, tournament_id)
    if not await is_any_round_drawn(session, tournament_id, RoundKind.PRELIMINARY):
        return None

    round_models = await _list_preliminary_rounds(session, tournament_id)
    await delete_debates(session, [round_model.id for round_model in round_models])
    return tournament_id


async def _list_preliminary_rounds(
    session: AsyncSession,
    tournament_id: int,
) -> list[models.Round]:
    round_models = await session.scalars(
        select(models.Round)
        .where(
            models.Round.tournament_id == tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
        )
        .order_by(models.Round.sequence),
    )
    return list(round_models)
