from sqlalchemy import Select
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.schemas.debate import Debate
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.debate import ListDebatesQuery


async def get_debate(
    session: AsyncSession,
    debate_id: int,
) -> Debate | None:
    """Get a debate via its ID.

    Args:
        session: The database session to use for the operation.
        debate_id: The ID of the debate to retrieve.

    Returns:
        The debate if found, None otherwise.
    """
    debate_models = await session.scalars(
        _select_debates().where(models.Debate.id == debate_id),
    )
    debate_model = debate_models.one_or_none()
    if debate_model is None:
        return None
    else:
        return debate_model.to_schema()


async def list_debates(
    session: AsyncSession,
    list_debates_query: ListDebatesQuery,
) -> list[Debate]:
    """List debates with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_debates_query: The query parameters.

    Returns:
        The list of debates matching the criteria.
    """
    query = (
        _select_debates()
        .order_by(models.Debate.id)
        .offset(list_debates_query.offset)
        .limit(list_debates_query.limit)
    )
    if list_debates_query.round_id is not None:
        query = query.filter(models.Debate.round_id == list_debates_query.round_id)

    result = await session.execute(query)
    debates = result.scalars().all()
    return [debate_model.to_schema() for debate_model in debates]


async def get_debate_details(
    session: AsyncSession,
    debate_id: int,
) -> DebateDetails | None:
    """Get a debate with its round, room, teams, and ballot."""
    debate_models = await session.scalars(
        _select_debate_details().where(models.Debate.id == debate_id),
    )
    debate_model = debate_models.one_or_none()
    if debate_model is None:
        return None

    return debate_model.to_details()


async def list_debate_details_in_round(
    session: AsyncSession,
    round_id: int,
) -> list[DebateDetails]:
    """List a round's debates, in the order of the tournament's list of rooms."""
    debate_models = await session.scalars(
        _select_debate_details()
        .join(models.Debate.debate_room)
        .join(models.DebateRoom.room)
        .where(models.Debate.round_id == round_id)
        .order_by(models.Room.sequence),
    )
    return [debate_model.to_details() for debate_model in debate_models]


async def list_debate_details_with_team(
    session: AsyncSession,
    team_id: int,
) -> list[DebateDetails]:
    """List the debates that a team is in, in order of round."""
    debate_models = await session.scalars(
        _select_debate_details()
        .join(models.Debate.teams)
        .where(models.DebateTeam.team_id == team_id)
        .order_by(models.Round.sequence),
    )
    return [debate_model.to_details() for debate_model in debate_models]


def _select_debates() -> Select[models.Debate]:
    return select(models.Debate).options(
        joinedload(models.Debate.debate_room),
        selectinload(models.Debate.teams),
    )


def _select_debate_details() -> Select[models.Debate]:
    return (
        select(models.Debate)
        .join(models.Debate.round)
        .options(
            contains_eager(models.Debate.round),
            joinedload(models.Debate.debate_room).joinedload(models.DebateRoom.room),
            selectinload(models.Debate.teams).options(
                joinedload(models.DebateTeam.team).selectinload(models.Team.speakers),
                selectinload(models.DebateTeam.speeches),
            ),
        )
    )
