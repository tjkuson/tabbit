import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import speaker as crud
from tabbit.database.schemas import speaker as db_schemas
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitTeamNotFoundError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import MissingOrInUse
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import TeamNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.speaker import ListSpeakersQuery
from tabbit.http.api.schemas.speaker import Speaker
from tabbit.http.api.schemas.speaker import SpeakerCreate
from tabbit.http.api.schemas.speaker import SpeakerPatch

speakers_router: Final = APIRouter(
    prefix="/speakers",
    tags=[Tags.SPEAKER],
)


@speakers_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        "The team does not exist, or the institution is not in the team's tournament",
        TeamNotFound,
        MissingOrInUse,
    ),
)
async def create_speaker(
    request: Request,
    response: Response,
    speaker: SpeakerCreate,
    session: SessionDep,
) -> Speaker:
    """Create a speaker."""
    speaker_create = db_schemas.SpeakerCreate(
        team_id=speaker.team_id,
        institution_id=speaker.institution_id,
        name=speaker.name,
    )
    try:
        db_speaker = await crud.create_speaker(session, speaker_create)
    except TabbitTeamNotFoundError as exc:
        raise RefusalError(TeamNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_speaker", speaker_id=db_speaker.id)
    )
    return Speaker.model_validate(db_speaker)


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

    return Speaker.model_validate(db_speaker)


@speakers_router.delete(
    "/{speaker_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("speaker")
    | conflict_response("The speaker has given a speech", MissingOrInUse),
)
async def delete_speaker(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an existing speaker."""
    deleted_id = await crud.delete_speaker(session, speaker_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")


@speakers_router.patch(
    "/{speaker_id}",
    responses=not_found_response("speaker")
    | conflict_response(
        "The institution is not in the speaker's tournament",
        MissingOrInUse,
    ),
)
async def patch_speaker(
    speaker_id: PositiveInt64,
    speaker_patch: SpeakerPatch,
    session: SessionDep,
) -> Speaker:
    """Patch an existing speaker."""
    db_patch = db_schemas.SpeakerPatch(**speaker_patch.model_dump())
    db_speaker = await crud.patch_speaker(session, speaker_id, db_patch)
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    return Speaker.model_validate(db_speaker)


@speakers_router.get("")
async def list_speakers(
    query: Annotated[ListSpeakersQuery, Query()],
    session: SessionDep,
) -> list[Speaker]:
    """List speakers with optional filtering and pagination."""
    db_query = db_schemas.ListSpeakersQuery(**query.model_dump())
    db_speakers = await crud.list_speakers(session, db_query)
    return [Speaker.model_validate(db_speaker) for db_speaker in db_speakers]
