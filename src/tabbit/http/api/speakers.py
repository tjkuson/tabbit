import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import speaker as crud
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.speaker import TabbitSpeakerHasSpokenError
from tabbit.database.operations.tag import TabbitTagsNotFoundError
from tabbit.database.operations.team import TabbitTeamNotFoundError
from tabbit.database.schemas import speaker as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import InstitutionNotFound
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SpeakerHasSpoken
from tabbit.http.api.problems import TagsNotFound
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
    responses=created_response()
    | conflict_response(TeamNotFound, InstitutionNotFound, TagsNotFound),
)
async def create_speaker(
    request: Request,
    response: Response,
    speaker: SpeakerCreate,
    session: SessionDep,
) -> Speaker:
    speaker_create = db_schemas.SpeakerCreate(
        team_id=speaker.team_id,
        institution_id=speaker.institution_id,
        name=speaker.name,
        tag_ids=frozenset(speaker.tag_ids),
    )
    try:
        db_speaker = await crud.create_speaker(session, speaker_create)
    except TabbitTeamNotFoundError as exc:
        raise RefusalError(TeamNotFound()) from exc
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
    except TabbitTagsNotFoundError as exc:
        raise RefusalError(TagsNotFound(tag_ids=sorted(exc.tag_ids))) from exc
    response.headers["Location"] = str(
        request.url_for("get_speaker", speaker_id=db_speaker.id)
    )
    return Speaker.from_schema(db_speaker)


@speakers_router.get(
    "/{speaker_id}",
    responses=not_found_response("speaker"),
)
async def get_speaker(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> Speaker:
    db_speaker = await crud.get_speaker(session, speaker_id)
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    return Speaker.from_schema(db_speaker)


@speakers_router.delete(
    "/{speaker_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("speaker") | conflict_response(SpeakerHasSpoken),
)
async def delete_speaker(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await crud.delete_speaker(session, speaker_id)
    except TabbitSpeakerHasSpokenError as exc:
        raise RefusalError(SpeakerHasSpoken()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")


@speakers_router.patch(
    "/{speaker_id}",
    responses=not_found_response("speaker")
    | conflict_response(InstitutionNotFound, TagsNotFound),
)
async def patch_speaker(
    speaker_id: PositiveInt64,
    speaker_patch: SpeakerPatch,
    session: SessionDep,
) -> Speaker:
    db_patch = speaker_patch.to_schema()
    try:
        db_speaker = await crud.patch_speaker(session, speaker_id, db_patch)
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
    except TabbitTagsNotFoundError as exc:
        raise RefusalError(TagsNotFound(tag_ids=sorted(exc.tag_ids))) from exc
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    return Speaker.from_schema(db_speaker)


@speakers_router.get("")
async def list_speakers(
    query: Annotated[ListSpeakersQuery, Query()],
    session: SessionDep,
) -> list[Speaker]:
    db_query = db_schemas.ListSpeakersQuery(**query.model_dump())
    db_speakers = await crud.list_speakers(session, db_query)
    return [Speaker.from_schema(db_speaker) for db_speaker in db_speakers]
