from collections.abc import Collection
from typing import final

from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.institution import is_institution_missing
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
    """Create a speaker in the database.

    Args:
        session: The database session to use for the operation.
        speaker_create: The speaker creation data.

    Returns:
        The created speaker.

    Raises:
        TabbitTeamNotFoundError: If the team does not exist.
        TabbitInstitutionNotFoundError: If the institution is not in the team's
            tournament.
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

    speaker_model = models.Speaker(
        tournament_id=team_model.tournament_id,
        team_id=team_model.id,
        institution_id=speaker_create.institution_id,
        name=speaker_create.name,
    )
    session.add(speaker_model)
    await session.flush()
    return speaker_model.to_schema()


async def get_speaker(
    session: AsyncSession,
    speaker_id: int,
) -> Speaker | None:
    """Get a speaker via its ID.

    Args:
        session: The database session to use for the operation.
        speaker_id: The ID of the speaker to retrieve.

    Returns:
        The speaker if found, None otherwise.
    """
    speaker_model = await session.get(models.Speaker, speaker_id)
    if speaker_model is None:
        return None
    else:
        return speaker_model.to_schema()


async def delete_speaker(
    session: AsyncSession,
    speaker_id: int,
) -> int | None:
    """Delete a speaker via its ID.

    Args:
        session: The database session to use for the operation.
        speaker_id: The ID of the speaker to delete.

    Returns:
        The speaker ID if deleted, None if the speaker was not found.

    Raises:
        TabbitSpeakerHasSpokenError: If the speaker has given a speech.
    """
    speaker_model = await session.get(models.Speaker, speaker_id)
    if speaker_model is None:
        return None

    has_spoken = await session.scalars(
        select(
            exists().where(
                models.Speech.team_id == speaker_model.team_id,
                models.Speech.speaker_id == speaker_id,
            ),
        ),
    )
    if has_spoken.one():
        raise TabbitSpeakerHasSpokenError

    await session.delete(speaker_model)
    await session.flush()
    return speaker_id


async def patch_speaker(
    session: AsyncSession,
    speaker_id: int,
    speaker_patch: SpeakerPatch,
) -> Speaker | None:
    """Patch a speaker.

    Args:
        session: The database session to use for the operation.
        speaker_id: The ID of the speaker to patch.
        speaker_patch: The partial speaker data to apply.

    Returns:
        The updated speaker, None if no speaker was found with the given ID.

    Raises:
        TabbitInstitutionNotFoundError: If the institution is not in the speaker's
            tournament.
    """
    speaker_model = await session.get(models.Speaker, speaker_id)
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

    await session.flush()
    return speaker_model.to_schema()


async def list_speakers(
    session: AsyncSession,
    list_speakers_query: ListSpeakersQuery,
) -> list[Speaker]:
    """List speakers with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_speakers_query: The query parameters.

    Returns:
        The list of speakers matching the criteria.
    """
    query = (
        select(models.Speaker)
        .order_by(models.Speaker.id)
        .offset(list_speakers_query.offset)
        .limit(list_speakers_query.limit)
    )
    if list_speakers_query.name is not None:
        query = query.filter(
            models.Speaker.name.icontains(list_speakers_query.name, autoescape=True)
        )
    if list_speakers_query.team_id is not None:
        query = query.filter(models.Speaker.team_id == list_speakers_query.team_id)
    if list_speakers_query.tournament_id is not None:
        query = query.filter(
            models.Speaker.tournament_id == list_speakers_query.tournament_id,
        )

    result = await session.execute(query)
    speakers = result.scalars().all()
    return [speaker.to_schema() for speaker in speakers]
