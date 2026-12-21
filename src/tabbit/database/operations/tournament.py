from typing import final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.tournament import ListTournamentsQuery
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitSlugTakenError(TabbitError):
    pass


@final
class TabbitTournamentNotFoundError(TabbitError):
    pass


async def create_tournament(
    session: AsyncSession,
    tournament_create: TournamentCreate,
) -> Tournament:
    """Create a tournament.

    Args:
        session: The database session to use for the operation.
        tournament_create: The tournament creation data.

    Returns:
        The created tournament.

    Raises:
        TabbitSlugTakenError: If another tournament has the slug.
    """
    if await get_tournament_by_slug(session, tournament_create.slug) is not None:
        raise TabbitSlugTakenError(f"The slug {tournament_create.slug} is taken.")

    tournament_model = models.Tournament(
        name=tournament_create.name,
        abbreviation=tournament_create.abbreviation,
        slug=tournament_create.slug,
        same_institution_rule=tournament_create.same_institution_rule,
        panel_institution_rule=tournament_create.panel_institution_rule,
    )
    session.add(tournament_model)
    await session.flush()
    return tournament_model.to_schema()


async def get_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> Tournament | None:
    """Get a tournament via its ID.

    Args:
        session: The database session to use for the operation.
        tournament_id: The ID of the tournament to retrieve.

    Returns:
        The tournament if found, None otherwise.
    """
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        return None
    else:
        return tournament_model.to_schema()


async def delete_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> int | None:
    """Delete a tournament via its ID.

    Args:
        session: The database session to use for the operation.
        tournament_id: The ID of the tournament to delete.

    Returns:
        The tournament ID if deleted, None if the tournament was not
        found.
    """
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        return None

    await session.delete(tournament_model)
    await session.flush()
    return tournament_id


async def patch_tournament(
    session: AsyncSession,
    tournament_id: int,
    tournament_patch: TournamentPatch,
) -> Tournament | None:
    """Patch a tournament.

    Args:
        session: The database session to use for the operation.
        tournament_id: The ID of the tournament to patch.
        tournament_patch: The partial tournament data to apply.

    Returns:
        The updated tournament, None if no tournament was found with
        the given ID.

    Raises:
        TabbitSlugTakenError: If another tournament has the new slug.
    """
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        return None

    if tournament_patch.slug is not Unset:
        slug_owner = await get_tournament_by_slug(session, tournament_patch.slug)
        if slug_owner is not None and slug_owner.id != tournament_id:
            raise TabbitSlugTakenError(f"The slug {tournament_patch.slug} is taken.")
        tournament_model.slug = tournament_patch.slug
    if tournament_patch.name is not Unset:
        tournament_model.name = tournament_patch.name
    if tournament_patch.abbreviation is not Unset:
        tournament_model.abbreviation = tournament_patch.abbreviation
    if tournament_patch.same_institution_rule is not Unset:
        tournament_model.same_institution_rule = tournament_patch.same_institution_rule
    if tournament_patch.panel_institution_rule is not Unset:
        tournament_model.panel_institution_rule = (
            tournament_patch.panel_institution_rule
        )

    await session.flush()
    return tournament_model.to_schema()


async def list_tournaments(
    session: AsyncSession,
    list_tournaments_query: ListTournamentsQuery,
) -> list[Tournament]:
    """List tournaments with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_tournaments_query: The query parameters.

    Returns:
        The list of tournaments matching the criteria.
    """
    query = (
        select(models.Tournament)
        .order_by(models.Tournament.id)
        .offset(list_tournaments_query.offset)
        .limit(list_tournaments_query.limit)
    )
    if list_tournaments_query.name is not None:
        query = query.filter(
            models.Tournament.name.icontains(
                list_tournaments_query.name,
                autoescape=True,
            )
        )

    result = await session.execute(query)
    tournaments = result.scalars().all()
    return [tournament.to_schema() for tournament in tournaments]


async def list_all_tournaments(session: AsyncSession) -> list[Tournament]:
    """List every tournament, in the order that they were added."""
    tournament_models = await session.scalars(
        select(models.Tournament).order_by(models.Tournament.id),
    )
    return [tournament_model.to_schema() for tournament_model in tournament_models]


async def get_tournament_by_slug(
    session: AsyncSession,
    slug: str,
) -> Tournament | None:
    """Get a tournament via its slug.

    Args:
        session: The database session to use for the operation.
        slug: The slug of the tournament to retrieve.

    Returns:
        The tournament if found, None otherwise.
    """
    query = select(models.Tournament).where(models.Tournament.slug == slug)
    result = await session.execute(query)
    tournament_model = result.scalar_one_or_none()
    if tournament_model is None:
        return None
    else:
        return tournament_model.to_schema()
