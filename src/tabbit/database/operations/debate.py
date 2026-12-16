from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.schemas.debate import Debate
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
    debate_model = await session.get(
        models.Debate,
        debate_id,
        options=[selectinload(models.Debate.teams)],
    )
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
        select(models.Debate)
        .order_by(models.Debate.id)
        .offset(list_debates_query.offset)
        .limit(list_debates_query.limit)
        .options(selectinload(models.Debate.teams))
    )
    if list_debates_query.round_id is not None:
        query = query.filter(models.Debate.round_id == list_debates_query.round_id)

    result = await session.execute(query)
    debates = result.scalars().all()
    return [debate_model.to_schema() for debate_model in debates]
