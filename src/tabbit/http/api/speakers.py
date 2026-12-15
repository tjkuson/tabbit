import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from pydantic import MISSING

from tabbit.database.operations import speaker as crud
from tabbit.database.schemas.speaker import ListSpeakersQuery as DBListSpeakersQuery
from tabbit.database.schemas.speaker import SpeakerCreate as DBSpeakerCreate
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.speaker import ListSpeakersQuery
from tabbit.http.api.schemas.speaker import Speaker
from tabbit.http.api.schemas.speaker import SpeakerCreate
from tabbit.http.api.schemas.speaker import SpeakerID
from tabbit.http.api.schemas.speaker import SpeakerPatch
from tabbit.sentinel import Unset

logger = logging.getLogger(__name__)

speakers_router: Final = APIRouter(
    prefix="/speaker",
    tags=[Tags.SPEAKER],
)


@speakers_router.post(
    "/create",
    responses=conflict_response("The team does not exist"),
)
async def create_speaker(
    speaker: SpeakerCreate,
    session: SessionDep,
) -> SpeakerID:
    """Create a speaker."""
    db_speaker = DBSpeakerCreate(**speaker.model_dump())
    speaker_id = await crud.create_speaker(session, db_speaker)
    logger.info("Created speaker.", extra={"speaker_id": speaker_id})
    return SpeakerID(id=speaker_id)


@speakers_router.get(
    "/{speaker_id}",
    responses=not_found_response("speaker"),
)
async def get_speaker(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> Speaker:
    """Get a speaker using its ID."""
    db_speaker = await crud.get_speaker(session, speaker_id)
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    logger.info("Got speaker by ID.", extra={"speaker_id": speaker_id})
    return Speaker.model_validate(db_speaker)


@speakers_router.delete(
    "/{speaker_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("speaker")
    | conflict_response("The speaker has given a speech"),
)
async def delete_speaker(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an existing speaker."""
    deleted_id = await crud.delete_speaker(session, speaker_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    logger.info("Deleted speaker by ID.", extra={"speaker_id": speaker_id})


@speakers_router.patch(
    "/{speaker_id}",
    responses=not_found_response("speaker"),
)
async def patch_speaker(
    speaker_id: PositiveInt64,
    speaker_patch: SpeakerPatch,
    session: SessionDep,
) -> Speaker:
    """Patch an existing speaker."""
    name = Unset if speaker_patch.name is MISSING else speaker_patch.name
    db_speaker = await crud.patch_speaker(session, speaker_id, name=name)
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    logger.info(
        "Patched speaker.",
        extra={"speaker_patch": speaker_patch},
    )
    return Speaker.model_validate(db_speaker)


@speakers_router.get("/")
async def list_speakers(
    query: Annotated[ListSpeakersQuery, Query()],
    session: SessionDep,
) -> list[Speaker]:
    """List speakers with optional filtering and pagination."""
    db_query = DBListSpeakersQuery(**query.model_dump())
    db_speakers = await crud.list_speakers(session, db_query)
    logger.info("Listed speakers.", extra={"query": query})
    return [Speaker.model_validate(db_speaker) for db_speaker in db_speakers]
