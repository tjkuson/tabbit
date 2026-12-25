from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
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
    """Delete a tag, which takes it off every speaker and judge.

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
    list_tags_query: ListTagsQuery,
) -> list[Tag]:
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


async def list_tags_in_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> list[Tag]:
    tag_models = await session.scalars(
        select(models.Tag)
        .where(models.Tag.tournament_id == tournament_id)
        .order_by(func.lower(models.Tag.name), models.Tag.id),
    )
    return [tag_model.to_schema() for tag_model in tag_models]


async def add_speakers_to_tag(
    session: AsyncSession,
    tag_id: int,
    speaker_ids: set[int],
) -> int | None:
    """Add speakers to a tag. One who already has the tag keeps it.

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
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Tag.tournament_id == tournament_id,
                models.Tag.name == name,
            ),
        ),
    )
    return is_taken.one()
