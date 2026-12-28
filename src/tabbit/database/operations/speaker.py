from collections.abc import Collection
from typing import final

from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.formats import operations_of
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.institution import is_institution_missing
from tabbit.database.operations.tag import check_tags
from tabbit.database.operations.team import TabbitTeamNotFoundError
from tabbit.database.schemas.speaker import ListSpeakersQuery
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.speaker import SpeakerCreate
from tabbit.database.schemas.speaker import SpeakerPatch
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitSpeakersNotFoundError(TabbitError):
    def __init__(self, speaker_ids: Collection[int]) -> None:
        super().__init__(f"Speakers {sorted(speaker_ids)} were not found.")
        self.speaker_ids = speaker_ids


@final
class TabbitSpeakerHasSpokenError(TabbitError):
    pass


async def create_speaker(
    session: AsyncSession,
    speaker_create: SpeakerCreate,
) -> Speaker:
    """Create a speaker.

    Raises:
        TabbitTeamNotFoundError: If the team does not exist.
        TabbitInstitutionNotFoundError: If the institution is not in the team's
            tournament.
        TabbitTagsNotFoundError: If a tag is not in the team's tournament.
    """
    team_model = await session.get(models.Team, speaker_create.team_id)
    if team_model is None:
        raise TabbitTeamNotFoundError
    if await is_institution_missing(
        session,
        team_model.tournament_id,
        speaker_create.institution_id,
    ):
        raise TabbitInstitutionNotFoundError
    await check_tags(session, team_model.tournament_id, speaker_create.tag_ids)

    speaker_model = models.Speaker(
        tournament_id=team_model.tournament_id,
        team_id=team_model.id,
        institution_id=speaker_create.institution_id,
        name=speaker_create.name,
        tags=[models.SpeakerTag(tag_id=tag_id) for tag_id in speaker_create.tag_ids],
    )
    session.add(speaker_model)
    await session.flush()
    return speaker_model.to_schema()


async def get_speaker(
    session: AsyncSession,
    speaker_id: int,
) -> Speaker | None:
    speaker_model = await session.get(
        models.Speaker,
        speaker_id,
        options=[selectinload(models.Speaker.tags)],
    )
    if speaker_model is None:
        return None
    else:
        return speaker_model.to_schema()


async def delete_speaker(
    session: AsyncSession,
    speaker_id: int,
) -> int | None:
    """Delete a speaker.

    Raises:
        TabbitSpeakerHasSpokenError: If the speaker has given a speech.
    """
    speaker_model = await session.get(models.Speaker, speaker_id)
    if speaker_model is None:
        return None

    if speaker_id in await list_speakers_in_results(session, speaker_model.team_id):
        raise TabbitSpeakerHasSpokenError

    await session.delete(speaker_model)
    await session.flush()
    return speaker_id


async def list_speakers_in_results(session: AsyncSession, team_id: int) -> set[int]:
    team_model = await session.get_one(models.Team, team_id)
    tournament_model = await session.get_one(
        models.Tournament,
        team_model.tournament_id,
    )
    operations = operations_of(tournament_model.format)
    return await operations.list_speakers_in_results(session, team_id)


async def patch_speaker(
    session: AsyncSession,
    speaker_id: int,
    speaker_patch: SpeakerPatch,
) -> Speaker | None:
    """Patch a speaker.

    Raises:
        TabbitInstitutionNotFoundError: If the institution is not in the speaker's
            tournament.
        TabbitTagsNotFoundError: If a tag is not in the speaker's tournament.
    """
    speaker_model = await session.get(
        models.Speaker,
        speaker_id,
        options=[selectinload(models.Speaker.tags)],
    )
    if speaker_model is None:
        return None

    if speaker_patch.institution_id is not Unset:
        if await is_institution_missing(
            session,
            speaker_model.tournament_id,
            speaker_patch.institution_id,
        ):
            raise TabbitInstitutionNotFoundError
        speaker_model.institution_id = speaker_patch.institution_id
    if speaker_patch.name is not Unset:
        speaker_model.name = speaker_patch.name
    if speaker_patch.tag_ids is not Unset:
        await check_tags(session, speaker_model.tournament_id, speaker_patch.tag_ids)
        speaker_model.tags = [
            models.SpeakerTag(tag_id=tag_id) for tag_id in speaker_patch.tag_ids
        ]

    await session.flush()
    return speaker_model.to_schema()


async def list_speakers(
    session: AsyncSession,
    list_speakers_query: ListSpeakersQuery,
) -> list[Speaker]:
    """List a tournament's speakers, in order of name."""
    query = (
        select(models.Speaker)
        .where(models.Speaker.tournament_id == list_speakers_query.tournament_id)
        .order_by(func.lower(models.Speaker.name), models.Speaker.id)
        .options(selectinload(models.Speaker.tags))
    )
    if list_speakers_query.team_id is not None:
        query = query.where(models.Speaker.team_id == list_speakers_query.team_id)
    if list_speakers_query.tag_id is not None:
        has_tag = models.SpeakerTag.tag_id == list_speakers_query.tag_id
        query = query.where(models.Speaker.tags.any(has_tag))

    speaker_models = await session.scalars(query)
    return [speaker_model.to_schema() for speaker_model in speaker_models]
