from collections.abc import Collection
from typing import final

from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.tag import Tag
from tabbit.database.schemas.tag import TagCreate
from tabbit.database.schemas.tag import TagPatch
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitTagNameTakenError(TabbitError):
    pass


@final
class TabbitTagsNotFoundError(TabbitError):
    def __init__(self, tag_ids: set[int]) -> None:
        super().__init__(f"Tags {tag_ids} were not found.")
        self.tag_ids = tag_ids


@final
class TabbitTagInUseError(TabbitError):
    pass


async def create_tag(
    session: AsyncSession,
    tag_create: TagCreate,
) -> Tag:
    """Create a tag.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitTagNameTakenError: If another tag in the tournament has the name.
    """
    tournament_model = await session.get(models.Tournament, tag_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_name_taken(session, tag_create.tournament_id, tag_create.name):
        raise TabbitTagNameTakenError

    tag_model = models.Tag(
        name=tag_create.name,
        tournament_id=tag_create.tournament_id,
    )
    session.add(tag_model)
    await session.flush()
    return tag_model.to_schema()


async def get_tag(
    session: AsyncSession,
    tag_id: int,
) -> Tag | None:
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None
    else:
        return tag_model.to_schema()


async def delete_tag(
    session: AsyncSession,
    tag_id: int,
) -> int | None:
    """Delete a tag, which takes it off every speaker.

    Raises:
        TabbitTagInUseError: If a break category's rule counts the tag.
    """
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None
    is_in_use = await session.scalars(
        select(exists().where(models.BreakCategoryTag.tag_id == tag_id)),
    )
    if is_in_use.one():
        raise TabbitTagInUseError

    await session.delete(tag_model)
    await session.flush()
    return tag_id


async def patch_tag(
    session: AsyncSession,
    tag_id: int,
    tag_patch: TagPatch,
) -> Tag | None:
    """Patch a tag.

    Raises:
        TabbitTagNameTakenError: If another tag in the tournament has the new name.
    """
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None

    if tag_patch.name is not Unset and tag_patch.name != tag_model.name:
        if await _is_name_taken(session, tag_model.tournament_id, tag_patch.name):
            raise TabbitTagNameTakenError
        tag_model.name = tag_patch.name

    await session.flush()
    return tag_model.to_schema()


async def list_tags(
    session: AsyncSession,
    tournament_id: int,
) -> list[Tag]:
    tag_models = await session.scalars(
        select(models.Tag)
        .where(models.Tag.tournament_id == tournament_id)
        .order_by(func.lower(models.Tag.name), models.Tag.id),
    )
    return [tag_model.to_schema() for tag_model in tag_models]


async def check_tags(
    session: AsyncSession,
    tournament_id: int,
    tag_ids: Collection[int],
) -> None:
    """Check that a tournament has these tags.

    Raises:
        TabbitTagsNotFoundError: If it does not have one of them.
    """
    found_ids = await session.scalars(
        select(models.Tag.id).where(
            models.Tag.id.in_(tag_ids),
            models.Tag.tournament_id == tournament_id,
        ),
    )
    missing_ids = set(tag_ids).difference(found_ids)
    if missing_ids != set():
        raise TabbitTagsNotFoundError(missing_ids)


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Tag.tournament_id == tournament_id,
                models.Tag.name == name,
            ),
        ),
    )
    return is_taken.one()
