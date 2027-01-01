import asyncio
import secrets
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from typing import assert_never
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.breaks import list_overtaken_breaks
from tabbit.database.operations.breaks import plan_round
from tabbit.database.operations.debate import list_debates_in_rounds
from tabbit.database.operations.draw_schedule import is_drawn_in_advance
from tabbit.database.operations.draw_schedule import record_start
from tabbit.database.operations.room_allocation import list_room_availability
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import is_any_preliminary_round_unfinished
from tabbit.database.operations.round import is_later_round_drawn
from tabbit.database.operations.round import is_round_drawn
from tabbit.database.operations.tab import load_tab
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.elimination import list_undrawn_debates
from tabbit.debating.formats import PreliminaryDebate
from tabbit.debating.rooms import give_out_rooms
from tabbit.debating.rooms import take_first_rooms
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
from tabbit.exceptions import TabbitError


@final
class TabbitRoundHasResultsError(TabbitError):
    pass


@final
class TabbitRoundHasJudgesError(TabbitError):
    pass


@final
class TabbitBreaksOutOfDateError(TabbitError):
    def __init__(self, category_ids: Sequence[int]) -> None:
        super().__init__(f"The breaks of {category_ids} do not follow the standings.")
        self.category_ids = category_ids


async def create_draw(
    session: AsyncSession,
    round_id: int,
    *,
    kept_breaks: Mapping[int, list[int]],
) -> list[DebateDetails] | None:
    """Draw a round's debates.

    `kept_breaks` has the breaks that stand, though they do not follow the standings.
    It gives the teams in each from the first seed, by the ID of its category.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitDrawnInAdvanceError: If the round is preliminary, and the tournament
            draws all of those at once.
        TabbitRoundUnfinishedError: If the round is preliminary, and an earlier
            round has not been drawn or is missing a result. A seeded round of a
            WSDC tournament can be drawn without the results.
        TabbitPreliminaryRoundUnfinishedError: If the round is an elimination round,
            and a preliminary round has not been drawn or is missing a result.
        TabbitRoundWithoutCategoryError: If the round is an elimination round that
            no category has.
        TabbitBreakRoundNotReadyError: If a category that has the round cannot be
            drawn yet.
        TabbitTeamInMultipleDebatesError: If a team would debate for more than one
            category.
        TabbitBreaksOutOfDateError: If the round is the first of a category, and its
            break or an earlier one that it depends on does not follow the standings,
            and is not one of `kept_breaks`.
        TabbitTeamCountError: If the round is preliminary, and it would have no
            teams or some debates would be short of teams.
        TabbitTeamsUnseededError: If the round is seeded, and only some of the teams
            are.
        TabbitRoomShortageError: If there are fewer available rooms than debates.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None
    if await is_round_drawn(session, round_model.id):
        raise TabbitRoundDrawnError(f"Round {round_model.id} already has debates.")

    match round_model.kind:
        case RoundKind.PRELIMINARY:
            debate_models = await _draw_preliminary_round(session, round_model)
        case RoundKind.ELIMINATION:
            debate_models = await _draw_elimination_round(
                session,
                round_model,
                kept_breaks,
            )
        case _:  # pragma: no cover
            assert_never(round_model.kind)
    session.add_all(debate_models)
    await session.flush()
    return await list_debates_in_rounds(session, [round_id])


async def _draw_preliminary_round(
    session: AsyncSession,
    round_model: models.Round,
) -> list[models.Debate]:
    availability = await list_team_availability(session, round_model.id)
    available_ids = [entry.team.id for entry in availability if entry.is_available]
    tab = await load_tab(session, round_model.tournament_id)
    debates = await asyncio.to_thread(
        tab.draw_round,
        round_model.rounds_before,
        available_ids,
        secrets.SystemRandom(),
    )
    await record_start(session, round_model.tournament_id)
    available_rooms = await list_available_rooms(session, round_model.id)
    return put_in_rooms(round_model, debates, available_rooms)


def put_in_rooms(
    round_model: models.Round,
    debates: Collection[PreliminaryDebate],
    available_rooms: Sequence[int],
) -> list[models.Debate]:
    """Give a preliminary round's new debates their rooms, by lot."""
    room_ids = give_out_rooms(
        len(debates),
        available_rooms,
        secrets.SystemRandom(),
    )
    return [
        models.Debate.from_draw(
            round_model,
            room_id,
            debate.positions,
            break_debate=None,
        )
        for debate, room_id in zip(debates, room_ids, strict=True)
    ]


async def _draw_elimination_round(
    session: AsyncSession,
    round_model: models.Round,
    kept_breaks: Mapping[int, list[int]],
) -> list[models.Debate]:
    if await is_any_preliminary_round_unfinished(session, round_model.tournament_id):
        raise TabbitPreliminaryRoundUnfinishedError

    planned = await plan_round(session, round_model.id)
    plans = {entry.category.id: entry.plan for entry in planned}
    to_draw = list_undrawn_debates(plans)
    out_of_date = [
        overtaken.category.id
        for overtaken in await list_overtaken_breaks(session, round_model.id)
        if kept_breaks.get(overtaken.category.id) != [*overtaken.made.team_ids]
    ]
    if len(out_of_date) > 0:
        raise TabbitBreaksOutOfDateError(out_of_date)

    available_rooms = await list_available_rooms(session, round_model.id)
    room_ids = take_first_rooms(len(to_draw), available_rooms)
    rules = round_model.format.rules
    return [
        models.Debate.from_draw(
            round_model,
            room_id,
            rules.place_in_elimination(debate.team_ids, secrets.SystemRandom()),
            break_debate=models.BreakDebate(
                break_category_id=debate.category_id,
                number=debate.number,
                advancing_count=debate.advancing_count,
            ),
        )
        for debate, room_id in zip(to_draw, room_ids, strict=True)
    ]


async def list_available_rooms(session: AsyncSession, round_id: int) -> list[int]:
    availability = await list_room_availability(session, round_id)
    return [entry.room.id for entry in availability if entry.is_available]


async def delete_draw(session: AsyncSession, round_id: int) -> int | None:
    """Delete every debate in a round, unless it has none.

    Raises what `check_draw_deletion` does.
    """
    if not await is_round_drawn(session, round_id):
        return None

    await check_draw_deletion(session, round_id)
    await delete_debates(session, [round_id])
    return round_id


async def check_draw_deletion(session: AsyncSession, round_id: int) -> None:
    """Check that the debates of a round can be deleted.

    Raises:
        TabbitRoundHasResultsError: If any of the debates has a result.
        TabbitRoundHasJudgesError: If any of the debates has a judge on it.
        TabbitDrawnInAdvanceError: If the round is preliminary, and the tournament
            draws all of those at once.
        TabbitLaterRoundDrawnError: If the round is preliminary, and a later round
            has debates.
    """
    await check_nothing_entered(session, [round_id])
    round_model = await session.get_one(models.Round, round_id)
    match round_model.kind:
        case RoundKind.PRELIMINARY:
            if await is_drawn_in_advance(session, round_model.tournament_id):
                raise TabbitDrawnInAdvanceError
            if await is_later_round_drawn(
                session,
                round_model.tournament_id,
                round_model.kind,
                round_model.sequence,
            ):
                raise TabbitLaterRoundDrawnError
        case RoundKind.ELIMINATION:
            pass
        case _:  # pragma: no cover
            assert_never(round_model.kind)


async def check_nothing_entered(
    session: AsyncSession,
    round_ids: Collection[int],
) -> None:
    """Check that the debates of these rounds have no results and no judges.

    Raises:
        TabbitRoundHasResultsError: If any of the debates has a result.
        TabbitRoundHasJudgesError: If any of the debates has a judge on it.
    """
    is_any_saved = await session.scalars(
        select(
            exists().where(
                models.Debate.round_id.in_(round_ids),
                models.Debate.result.has(),
            ),
        ),
    )
    if is_any_saved.one():
        raise TabbitRoundHasResultsError
    is_any_placed = await session.scalars(
        select(exists().where(models.DebateJudge.round_id.in_(round_ids))),
    )
    if is_any_placed.one():
        raise TabbitRoundHasJudgesError


async def delete_debates(session: AsyncSession, round_ids: Collection[int]) -> None:
    """Delete the debates of these rounds, and forget that they were announced."""
    await session.execute(
        delete(models.AnnouncedDraw).where(
            models.AnnouncedDraw.round_id.in_(round_ids)
        ),
    )
    await session.execute(
        delete(models.Debate).where(models.Debate.round_id.in_(round_ids)),
    )
