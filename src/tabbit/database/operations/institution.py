import unicodedata
from collections.abc import Collection

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy import union
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.institution import InstitutionCreate
from tabbit.database.schemas.institution import InstitutionPatch
from tabbit.database.schemas.institution import ListInstitutionsQuery
from tabbit.exceptions import TabbitInstitutionNameTakenError
from tabbit.sentinel import Unset


async def create_institution(
    session: AsyncSession,
    institution_create: InstitutionCreate,
) -> Institution:
    """Create an institution.

    Args:
        session: The database session to use for the operation.
        institution_create: The institution creation data.

    Returns:
        The created institution.

    Raises:
        sqlalchemy.exc.IntegrityError: If the tournament does not exist.
        TabbitInstitutionNameTakenError: If another institution in the tournament has
            the name.
    """
    name_key = _make_name_key(institution_create.name)
    if await _is_name_key_taken(session, institution_create.tournament_id, name_key):
        raise TabbitInstitutionNameTakenError

    institution_model = models.Institution(
        tournament_id=institution_create.tournament_id,
        name=institution_create.name,
        name_key=name_key,
    )
    session.add(institution_model)
    await session.flush()
    return institution_model.to_schema()


async def add_institutions(
    session: AsyncSession,
    tournament_id: int,
    names: Collection[str],
) -> None:
    """Add the institutions that a tournament does not have yet, once each."""
    institutions = [
        {"tournament_id": tournament_id, "name": name, "name_key": _make_name_key(name)}
        for name in names
    ]
    add_missing = insert(models.Institution).on_conflict_do_nothing()
    await session.execute(add_missing, institutions)


async def get_institution(
    session: AsyncSession,
    institution_id: int,
) -> Institution | None:
    """Get an institution via its ID.

    Args:
        session: The database session to use for the operation.
        institution_id: The ID of the institution to retrieve.

    Returns:
        The institution if found, None otherwise.
    """
    institution_model = await session.get(models.Institution, institution_id)
    if institution_model is None:
        return None
    else:
        return institution_model.to_schema()


async def delete_institution(
    session: AsyncSession,
    institution_id: int,
) -> int | None:
    """Delete an institution via its ID.

    Args:
        session: The database session to use for the operation.
        institution_id: The ID of the institution to delete.

    Returns:
        The institution ID if deleted, None if the institution was not found.

    Raises:
        sqlalchemy.exc.IntegrityError: If a speaker or judge is from the institution, or
            a judge has a conflict with it.
    """
    return await session.scalar(
        delete(models.Institution)
        .where(models.Institution.id == institution_id)
        .returning(models.Institution.id),
    )


async def patch_institution(
    session: AsyncSession,
    institution_id: int,
    institution_patch: InstitutionPatch,
) -> Institution | None:
    """Patch an institution.

    Args:
        session: The database session to use for the operation.
        institution_id: The ID of the institution to patch.
        institution_patch: The partial institution data to apply.

    Returns:
        The updated institution, None if no institution was found with the given ID.

    Raises:
        TabbitInstitutionNameTakenError: If another institution in the tournament has
            the new name.
    """
    institution_model = await session.get(models.Institution, institution_id)
    if institution_model is None:
        return None

    if institution_patch.name is not Unset:
        name_key = _make_name_key(institution_patch.name)
        if name_key != institution_model.name_key and await _is_name_key_taken(
            session,
            institution_model.tournament_id,
            name_key,
        ):
            raise TabbitInstitutionNameTakenError
        institution_model.name = institution_patch.name
        institution_model.name_key = name_key

    await session.flush()
    return institution_model.to_schema()


async def list_institutions(
    session: AsyncSession,
    list_institutions_query: ListInstitutionsQuery,
) -> list[Institution]:
    """List institutions with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_institutions_query: The query parameters.

    Returns:
        The list of institutions matching the criteria.
    """
    query = (
        select(models.Institution)
        .order_by(models.Institution.id)
        .offset(list_institutions_query.offset)
        .limit(list_institutions_query.limit)
    )
    if list_institutions_query.name is not None:
        query = query.where(
            models.Institution.name_key.contains(
                _make_name_key(list_institutions_query.name),
                autoescape=True,
            ),
        )
    if list_institutions_query.tournament_id is not None:
        query = query.where(
            models.Institution.tournament_id == list_institutions_query.tournament_id,
        )

    institution_models = await session.scalars(query)
    return [institution_model.to_schema() for institution_model in institution_models]


async def list_institutions_in_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> list[Institution]:
    """List a tournament's institutions, in order of name."""
    institution_models = await session.scalars(
        select(models.Institution)
        .where(models.Institution.tournament_id == tournament_id)
        .order_by(models.Institution.name_key),
    )
    return [institution_model.to_schema() for institution_model in institution_models]


async def list_used_institution_ids(
    session: AsyncSession,
    tournament_id: int,
) -> set[int]:
    """List the institutions of speakers and judges, which cannot be deleted."""
    used_ids = await session.scalars(
        union(
            select(models.Institution.id)
            .join(
                models.Speaker,
                models.Speaker.institution_id == models.Institution.id,
            )
            .where(models.Institution.tournament_id == tournament_id),
            select(models.Institution.id)
            .join(models.Judge, models.Judge.institution_id == models.Institution.id)
            .where(models.Institution.tournament_id == tournament_id),
            select(models.InstitutionConflict.institution_id).where(
                models.InstitutionConflict.tournament_id == tournament_id,
            ),
        ),
    )
    return set(used_ids)


def _make_name_key(name: str) -> str:
    """Make a key that ignores capitals, letter styles, apostrophe styles, and spacing.

    Accents still count, because two names can differ only by an accent. Ignoring
    capitals can split an accent from its letter, so the last step joins them again.
    """
    plain = unicodedata.normalize("NFKC", name)
    folded = plain.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'").casefold()
    spaced = " ".join(folded.split())
    return unicodedata.normalize("NFKC", spaced)


async def _is_name_key_taken(
    session: AsyncSession,
    tournament_id: int,
    name_key: str,
) -> bool:
    """Say whether an institution in the tournament has this name key."""
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Institution.tournament_id == tournament_id,
                models.Institution.name_key == name_key,
            ),
        ),
    )
    return is_taken.one()
