from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy import union
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.conflict_kind import ConflictKindCreate
from tabbit.database.schemas.conflict_kind import ConflictKindPatch
from tabbit.database.schemas.conflict_kind import ListConflictKindsQuery
from tabbit.exceptions import TabbitConflictKindNameTakenError
from tabbit.sentinel import Unset


async def create_conflict_kind(
    session: AsyncSession,
    kind_create: ConflictKindCreate,
) -> ConflictKind:
    """Create a kind of conflict.

    Raises:
        sqlalchemy.exc.IntegrityError: If the tournament does not exist.
        TabbitConflictKindNameTakenError: If another kind in the tournament has the
            name.
    """
    if await _is_name_taken(session, kind_create.tournament_id, kind_create.name):
        raise TabbitConflictKindNameTakenError

    kind_model = models.ConflictKind(
        tournament_id=kind_create.tournament_id,
        name=kind_create.name,
        level=kind_create.level,
    )
    session.add(kind_model)
    await session.flush()
    return kind_model.to_schema()


async def get_conflict_kind(
    session: AsyncSession,
    kind_id: int,
) -> ConflictKind | None:
    """Get a kind of conflict via its ID, or None if it was not found."""
    kind_model = await session.get(models.ConflictKind, kind_id)
    if kind_model is None:
        return None
    else:
        return kind_model.to_schema()


async def delete_conflict_kind(
    session: AsyncSession,
    kind_id: int,
) -> int | None:
    """Delete a kind of conflict via its ID.

    Returns:
        The kind's ID if deleted, None if it was not found.

    Raises:
        sqlalchemy.exc.IntegrityError: If a judge has a conflict of this kind.
    """
    return await session.scalar(
        delete(models.ConflictKind)
        .where(models.ConflictKind.id == kind_id)
        .returning(models.ConflictKind.id),
    )


async def patch_conflict_kind(
    session: AsyncSession,
    kind_id: int,
    kind_patch: ConflictKindPatch,
) -> ConflictKind | None:
    """Patch a kind of conflict.

    Returns:
        The updated kind, None if it was not found.

    Raises:
        TabbitConflictKindNameTakenError: If another kind in the tournament has the
            new name.
    """
    kind_model = await session.get(models.ConflictKind, kind_id)
    if kind_model is None:
        return None

    if kind_patch.name is not Unset and kind_patch.name != kind_model.name:
        if await _is_name_taken(session, kind_model.tournament_id, kind_patch.name):
            raise TabbitConflictKindNameTakenError
        kind_model.name = kind_patch.name
    if kind_patch.level is not Unset:
        kind_model.level = kind_patch.level

    await session.flush()
    return kind_model.to_schema()


async def list_conflict_kinds(
    session: AsyncSession,
    list_kinds_query: ListConflictKindsQuery,
) -> list[ConflictKind]:
    """List kinds of conflict with optional filtering and pagination."""
    query = (
        select(models.ConflictKind)
        .order_by(models.ConflictKind.id)
        .offset(list_kinds_query.offset)
        .limit(list_kinds_query.limit)
    )
    if list_kinds_query.name is not None:
        query = query.where(
            models.ConflictKind.name.icontains(list_kinds_query.name, autoescape=True),
        )
    if list_kinds_query.tournament_id is not None:
        query = query.where(
            models.ConflictKind.tournament_id == list_kinds_query.tournament_id,
        )

    kind_models = await session.scalars(query)
    return [kind_model.to_schema() for kind_model in kind_models]


async def list_conflict_kinds_in_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> list[ConflictKind]:
    """List a tournament's kinds of conflict, in the order that they were added."""
    kind_models = await session.scalars(
        select(models.ConflictKind)
        .where(models.ConflictKind.tournament_id == tournament_id)
        .order_by(models.ConflictKind.id),
    )
    return [kind_model.to_schema() for kind_model in kind_models]


async def list_used_conflict_kind_ids(
    session: AsyncSession,
    tournament_id: int,
) -> set[int]:
    """List the kinds that a judge has a conflict of, which cannot be deleted."""
    used_ids = await session.scalars(
        union(
            select(models.InstitutionConflict.kind_id).where(
                models.InstitutionConflict.tournament_id == tournament_id,
            ),
            select(models.SpeakerConflict.kind_id).where(
                models.SpeakerConflict.tournament_id == tournament_id,
            ),
        ),
    )
    return set(used_ids)


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    """Say whether a kind of conflict in the tournament has this name."""
    is_taken = await session.scalars(
        select(
            exists().where(
                models.ConflictKind.tournament_id == tournament_id,
                models.ConflictKind.name == name,
            ),
        ),
    )
    return is_taken.one()
