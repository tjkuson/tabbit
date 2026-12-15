from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.round import ListRoundsQuery
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundPatch
from tabbit.exceptions import TabbitRoundHasBallotsError
from tabbit.sentinel import Unset


async def create_round(
    session: AsyncSession,
    round_create: RoundCreate,
) -> int:
    """Create a round in the database.

    Args:
        session: The database session to use for the operation.
        round_create: The round creation data.

    Returns:
        The ID of the created round.

    Raises:
        sqlalchemy.exc.IntegrityError: When unique constraints are violated.
    """
    round_model = models.Round(
        name=round_create.name,
        abbreviation=round_create.abbreviation,
        tournament_id=round_create.tournament_id,
        sequence=round_create.sequence,
        status=round_create.status,
    )
    session.add(round_model)
    await session.commit()
    return round_model.id


async def get_round(
    session: AsyncSession,
    round_id: int,
) -> Round | None:
    """Get a round via its ID.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to retrieve.

    Returns:
        The round if found, None otherwise.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None
    else:
        return round_model.to_schema()


async def delete_round(
    session: AsyncSession,
    round_id: int,
) -> int | None:
    """Delete a round and its draw.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to delete.

    Returns:
        The round ID if deleted, None if the round was not found.

    Raises:
        TabbitRoundHasBallotsError: If any of the round's debates has a ballot.
    """
    has_ballots = (
        select(models.Speech)
        .join(models.DebateTeam)
        .where(models.DebateTeam.round_id == round_id)
        .exists()
    )
    # If this were a separate check, a ballot could be saved just after it and then
    # be deleted too.
    deleted_id = await session.scalar(
        delete(models.Round)
        .where(models.Round.id == round_id, ~has_ballots)
        .returning(models.Round.id),
    )
    if deleted_id is None and await session.get(models.Round, round_id) is not None:
        raise TabbitRoundHasBallotsError(f"Round {round_id} has ballots.")

    await session.commit()
    return deleted_id


async def patch_round(
    session: AsyncSession,
    round_id: int,
    round_patch: RoundPatch,
) -> Round | None:
    """Patch a round.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to patch.
        round_patch: The partial round data to apply.

    Returns:
        The updated round, None if no round was found with the given ID.

    Raises:
        sqlalchemy.exc.IntegrityError: When unique constraints are violated.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None

    if round_patch.name is not Unset:
        round_model.name = round_patch.name
    if round_patch.abbreviation is not Unset:
        round_model.abbreviation = round_patch.abbreviation
    if round_patch.sequence is not Unset:
        round_model.sequence = round_patch.sequence
    if round_patch.status is not Unset:
        round_model.status = round_patch.status

    await session.commit()
    return round_model.to_schema()


async def list_rounds(
    session: AsyncSession,
    list_rounds_query: ListRoundsQuery,
) -> list[Round]:
    """List rounds with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_rounds_query: The query parameters.

    Returns:
        The list of rounds matching the criteria.
    """
    query = (
        select(models.Round)
        .order_by(models.Round.tournament_id, models.Round.sequence)
        .offset(list_rounds_query.offset)
        .limit(list_rounds_query.limit)
    )
    if list_rounds_query.name is not None:
        query = query.filter(
            models.Round.name.icontains(list_rounds_query.name, autoescape=True)
        )
    if list_rounds_query.tournament_id is not None:
        query = query.filter(
            models.Round.tournament_id == list_rounds_query.tournament_id
        )
    if list_rounds_query.status is not None:
        query = query.filter(models.Round.status == list_rounds_query.status)

    result = await session.execute(query)
    rounds = result.scalars().all()
    return [round_model.to_schema() for round_model in rounds]
