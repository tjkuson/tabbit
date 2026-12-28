from collections.abc import Collection
from operator import attrgetter
from typing import final

from sqlalchemy import ColumnElement
from sqlalchemy import and_
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.draw_schedule import get_draw_schedule
from tabbit.database.operations.formats import operations_of
from tabbit.database.operations.round import round_order
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.debate import ListDebatesQuery
from tabbit.debating import debates
from tabbit.debating.debates import DebateId
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError


@final
class TabbitDebateNotFoundError(TabbitError):
    pass


async def is_debate(session: AsyncSession, debate_id: int) -> bool:
    return await session.get(models.Debate, debate_id) is not None


async def list_debates(
    session: AsyncSession,
    list_debates_query: ListDebatesQuery,
) -> list[DebateDetails]:
    """List a tournament's debates, in order of ID."""
    conditions = [models.Debate.tournament_id == list_debates_query.tournament_id]
    if list_debates_query.round_id is not None:
        conditions.append(models.Debate.round_id == list_debates_query.round_id)
    category_id = list_debates_query.break_category_id
    if category_id is not None:
        is_in_category = models.BreakDebate.break_category_id == category_id
        conditions.append(models.Debate.break_debate.has(is_in_category))
    if list_debates_query.team_id is not None:
        conditions.append(_has_team(list_debates_query.team_id))
    if list_debates_query.judge_id is not None:
        conditions.append(_has_judge(list_debates_query.judge_id))
    return await _list_details_by_id(session, and_(*conditions))


async def list_debates_in_rounds(
    session: AsyncSession,
    round_ids: Collection[int],
) -> list[DebateDetails]:
    """List every debate in these rounds, in order of ID."""
    return await _list_details_by_id(session, models.Debate.round_id.in_(round_ids))


async def list_debate_statuses(
    session: AsyncSession,
    round_id: int,
) -> dict[DebateId, DebateStatus]:
    rows = await session.execute(
        select(
            models.Debate.id,
            models.is_forfeit(),
            models.Debate.result.has(),
        ).where(models.Debate.round_id == round_id),
    )
    statuses = {}
    for debate_id, is_forfeit, has_result in rows:
        if is_forfeit:
            status = DebateStatus.FORFEITED
        elif has_result:
            status = DebateStatus.HELD
        else:
            status = DebateStatus.TO_BE_HELD
        statuses[DebateId(debate_id)] = status
    return statuses


async def get_debate_details(
    session: AsyncSession,
    debate_id: int,
) -> DebateDetails | None:
    found = await _list_details(session, models.Debate.id == debate_id)
    return found[0] if len(found) > 0 else None


async def list_preliminary_revisions(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, int]:
    """Give the revision of each debate in a tournament's preliminary rounds, by ID."""
    rows = await session.execute(
        select(models.Debate.id, models.Debate.revision)
        .join(models.Debate.round)
        .where(
            models.Round.tournament_id == tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
        )
        .order_by(models.Debate.id),
    )
    return {debate_id: revision for debate_id, revision in rows}


async def list_debate_details_in_round(
    session: AsyncSession,
    round_id: int,
) -> list[DebateDetails]:
    """List a round's debates, in the order of the tournament's list of rooms."""
    return await _list_details(session, models.Debate.round_id == round_id)


async def list_elimination_debates(
    session: AsyncSession,
    category_id: int,
    round_id: int,
) -> dict[int, debates.EliminationDebate]:
    """Give the debates of a category's round, by their number in it."""
    debate_models = await _load_debates(
        session,
        models.Debate.break_debate.has(
            and_(
                models.BreakDebate.break_category_id == category_id,
                models.BreakDebate.round_id == round_id,
            ),
        ),
    )
    return {
        debate_model.break_debate.number: _to_elimination(
            debate_model,
            debate_model.break_debate,
        )
        for debate_model in debate_models
        if debate_model.break_debate is not None
    }


async def list_debate_details_with_team(
    session: AsyncSession,
    team_id: int,
) -> list[DebateDetails]:
    """List the debates that a team is in, in order of round."""
    return await _list_details(session, _has_team(team_id))


async def list_debate_details_with_judge(
    session: AsyncSession,
    judge_id: int,
) -> list[DebateDetails]:
    """List the debates that a judge is on, in order of round."""
    return await _list_details(session, _has_judge(judge_id))


def _has_team(team_id: int) -> ColumnElement[bool]:
    return models.Debate.teams.any(models.DebateTeam.team_id == team_id)


def _has_judge(judge_id: int) -> ColumnElement[bool]:
    return models.Debate.judges.any(models.DebateJudge.judge_id == judge_id)


def _to_domain(debate_model: models.Debate, schedule: DrawSchedule) -> debates.Debate:
    if debate_model.break_debate is None:
        operations = operations_of(debate_model.format)
        return operations.to_preliminary(debate_model, schedule)
    else:
        return _to_elimination(debate_model, debate_model.break_debate)


def _to_elimination(
    debate_model: models.Debate,
    break_debate: models.BreakDebate,
) -> debates.EliminationDebate:
    operations = operations_of(debate_model.format)
    return operations.to_elimination(debate_model, break_debate)


async def _list_details_by_id(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> list[DebateDetails]:
    details = await _list_details(session, is_wanted)
    return sorted(details, key=attrgetter("id"))


async def _list_details(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> list[DebateDetails]:
    debate_models = await _load_debates(session, is_wanted)
    schedules = {
        tournament_id: await get_draw_schedule(session, tournament_id)
        for tournament_id in {
            debate_model.tournament_id for debate_model in debate_models
        }
    }
    return [
        debate_model.to_details(
            _to_domain(debate_model, schedules[debate_model.tournament_id]),
        )
        for debate_model in debate_models
    ]


async def _load_debates(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> list[models.Debate]:
    """Load the debates of each format, in order of round and then of room.

    Those that the session has already are loaded again, as they can have changed.
    """
    formats = await session.scalars(
        select(models.Debate.format).where(is_wanted).distinct(),
    )
    loaded: list[models.Debate] = []
    for format_ in formats.all():
        debate_models = await session.scalars(
            select(models.Debate)
            .join(models.Debate.round)
            .join(models.Debate.debate_room)
            .join(models.DebateRoom.room)
            .where(is_wanted, models.Debate.format == format_)
            .order_by(*round_order(), models.Room.sequence)
            .options(
                contains_eager(models.Debate.round),
                contains_eager(models.Debate.debate_room).contains_eager(
                    models.DebateRoom.room,
                ),
                selectinload(models.Debate.teams).options(
                    joinedload(models.DebateTeam.position),
                    joinedload(models.DebateTeam.team)
                    .selectinload(models.Team.speakers)
                    .selectinload(models.Speaker.tags),
                ),
                selectinload(models.Debate.judges),
                joinedload(models.Debate.toss),
                joinedload(models.Debate.break_debate),
                *operations_of(format_).loading_results(),
            )
            .execution_options(populate_existing=True),
        )
        loaded += debate_models
    return loaded
