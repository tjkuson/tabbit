from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.tag import ListTagsQuery
from tabbit.database.schemas.tag import Tag
from tabbit.database.schemas.tag import TagCreate
from tabbit.database.schemas.tag import TagPatch
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitTagNameTakenError(TabbitError):
    pass


async def create_tag(
    session: AsyncSession,
    tag_create: TagCreate,
) -> Tag:
    """Create a tag in the database.

    Args:
        session: The database session to use for the operation.
        tag_create: The tag creation data.

    Returns:
        The created tag.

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
    """Get a tag via its ID.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag to retrieve.

    Returns:
        The tag if found, None otherwise.
    """
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None
    else:
        return tag_model.to_schema()


async def delete_tag(
    session: AsyncSession,
    tag_id: int,
) -> int | None:
    """Delete a tag via its ID.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag to delete.

    Returns:
        The tag ID if deleted, None if the tag was not found.
    """
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None

    await session.delete(tag_model)
    await session.flush()
    return tag_id


async def patch_tag(
    session: AsyncSession,
    tag_id: int,
    tag_patch: TagPatch,
) -> Tag | None:
    """Patch a tag.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag to patch.
        tag_patch: The partial tag data to apply.

    Returns:
        The updated tag, None if no tag was found with the given ID.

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
    list_tags_query: ListTagsQuery,
) -> list[Tag]:
    """List tags with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_tags_query: The query parameters.

    Returns:
        The list of tags matching the criteria.
    """
    query = (
        select(models.Tag)
        .order_by(models.Tag.id)
        .offset(list_tags_query.offset)
        .limit(list_tags_query.limit)
    )
    if list_tags_query.name is not None:
        query = query.filter(
            models.Tag.name.icontains(list_tags_query.name, autoescape=True)
        )
    if list_tags_query.tournament_id is not None:
        query = query.filter(models.Tag.tournament_id == list_tags_query.tournament_id)
    if list_tags_query.speaker_id is not None:
        query = query.join(models.SpeakerTag).filter(
            models.SpeakerTag.speaker_id == list_tags_query.speaker_id
        )
    if list_tags_query.judge_id is not None:
        query = query.join(models.JudgeTag).filter(
            models.JudgeTag.judge_id == list_tags_query.judge_id
        )

    result = await session.execute(query)
    tags = result.scalars().all()
    return [tag.to_schema() for tag in tags]


async def add_speakers_to_tag(
    session: AsyncSession,
    tag_id: int,
    speaker_ids: set[int],
) -> int | None:
    """Add speakers to a tag. One who already has the tag keeps it.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag.
        speaker_ids: The IDs of the speakers to add.

    Returns:
        The tag ID if successful, None if the tag was not found.

    Raises:
        TabbitSpeakersNotFoundError: If a speaker is not in the tag's tournament.
    """
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None

    found_ids = await session.scalars(
        select(models.Speaker.id).where(
            models.Speaker.id.in_(speaker_ids),
            models.Speaker.tournament_id == tag_model.tournament_id,
        ),
    )
    missing_ids = speaker_ids - set(found_ids)
    if missing_ids != set():
        raise TabbitSpeakersNotFoundError(missing_ids)

    if len(speaker_ids) > 0:
        await session.execute(
            insert(models.SpeakerTag).on_conflict_do_nothing(),
            [
                {
                    "speaker_id": speaker_id,
                    "tag_id": tag_id,
                    "tournament_id": tag_model.tournament_id,
                }
                for speaker_id in speaker_ids
            ],
        )
    return tag_id


async def remove_speaker_from_tag(
    session: AsyncSession,
    tag_id: int,
    speaker_id: int,
) -> int | None:
    """Remove a speaker from a tag.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag.
        speaker_id: The ID of the speaker to remove.

    Returns:
        The tag ID if successful, None if the association was not found.
    """
    removed_tag_id = await session.scalar(
        delete(models.SpeakerTag)
        .where(
            models.SpeakerTag.tag_id == tag_id,
            models.SpeakerTag.speaker_id == speaker_id,
        )
        .returning(models.SpeakerTag.tag_id),
    )
    return removed_tag_id


async def list_speakers_for_tag(
    session: AsyncSession,
    tag_id: int,
) -> list[Speaker]:
    """List speakers associated with a tag.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag.

    Returns:
        The list of speakers associated with the tag.
    """
    query = (
        select(models.Speaker)
        .join(models.SpeakerTag)
        .filter(models.SpeakerTag.tag_id == tag_id)
        .order_by(models.Speaker.id)
    )
    result = await session.execute(query)
    speakers = result.scalars().all()
    return [speaker.to_schema() for speaker in speakers]


async def add_judges_to_tag(
    session: AsyncSession,
    tag_id: int,
    judge_ids: set[int],
) -> int | None:
    """Add judges to a tag. One who already has the tag keeps it.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag.
        judge_ids: The IDs of the judges to add.

    Returns:
        The tag ID if successful, None if the tag was not found.

    Raises:
        TabbitJudgesNotFoundError: If a judge is not in the tag's tournament.
    """
    tag_model = await session.get(models.Tag, tag_id)
    if tag_model is None:
        return None

    found_ids = await session.scalars(
        select(models.Judge.id).where(
            models.Judge.id.in_(judge_ids),
            models.Judge.tournament_id == tag_model.tournament_id,
        ),
    )
    missing_ids = judge_ids - set(found_ids)
    if missing_ids != set():
        raise TabbitJudgesNotFoundError(missing_ids)

    if len(judge_ids) > 0:
        await session.execute(
            insert(models.JudgeTag).on_conflict_do_nothing(),
            [
                {
                    "judge_id": judge_id,
                    "tag_id": tag_id,
                    "tournament_id": tag_model.tournament_id,
                }
                for judge_id in judge_ids
            ],
        )
    return tag_id


async def remove_judge_from_tag(
    session: AsyncSession,
    tag_id: int,
    judge_id: int,
) -> int | None:
    """Remove a judge from a tag.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag.
        judge_id: The ID of the judge to remove.

    Returns:
        The tag ID if successful, None if the association was not found.
    """
    removed_tag_id = await session.scalar(
        delete(models.JudgeTag)
        .where(models.JudgeTag.tag_id == tag_id, models.JudgeTag.judge_id == judge_id)
        .returning(models.JudgeTag.tag_id),
    )
    return removed_tag_id


async def list_judges_for_tag(
    session: AsyncSession,
    tag_id: int,
) -> list[Judge]:
    """List judges associated with a tag.

    Args:
        session: The database session to use for the operation.
        tag_id: The ID of the tag.

    Returns:
        The list of judges associated with the tag.
    """
    query = (
        select(models.Judge)
        .join(models.JudgeTag)
        .filter(models.JudgeTag.tag_id == tag_id)
        .order_by(models.Judge.id)
    )
    result = await session.execute(query)
    judges = result.scalars().all()
    return [judge.to_schema() for judge in judges]


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    """Say whether a tag in the tournament has this name."""
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Tag.tournament_id == tournament_id,
                models.Tag.name == name,
            ),
        ),
    )
    return is_taken.one()
