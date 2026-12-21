import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import speaker as crud
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.speaker import TabbitSpeakerHasSpokenError
from tabbit.database.operations.team import TabbitTeamNotFoundError
from tabbit.database.schemas import speaker as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import InstitutionNotFound
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SpeakerHasSpoken
from tabbit.http.api.problems import TeamNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.conflict import SpeakerInstitutionConflict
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
        InstitutionNotFound,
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
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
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
    | conflict_response("The speaker has given a speech", SpeakerHasSpoken),
)
async def delete_speaker(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a speaker who has not given a speech."""
    try:
        deleted_id = await crud.delete_speaker(session, speaker_id)
    except TabbitSpeakerHasSpokenError as exc:
        raise RefusalError(SpeakerHasSpoken()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")


@speakers_router.patch(
    "/{speaker_id}",
    responses=not_found_response("speaker")
    | conflict_response(
        "The institution is not in the speaker's tournament",
        InstitutionNotFound,
    ),
)
async def patch_speaker(
    speaker_id: PositiveInt64,
    speaker_patch: SpeakerPatch,
    session: SessionDep,
) -> Speaker:
    """Patch an existing speaker."""
    db_patch = db_schemas.SpeakerPatch(**speaker_patch.model_dump())
    try:
        db_speaker = await crud.patch_speaker(session, speaker_id, db_patch)
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    return Speaker.model_validate(db_speaker)


@speakers_router.get(
    "/{speaker_id}/institution-conflicts",
    responses=not_found_response("speaker"),
)
async def list_institution_conflicts(
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> list[SpeakerInstitutionConflict]:
    """List the conflicts that were recorded between a speaker and institutions.

    Being from an institution is not a recorded conflict, so it is not here. The
    tournament's rule covers it.
    """
    if await crud.get_speaker(session, speaker_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    conflicts = await conflict_crud.list_speaker_institution_conflicts(
        session,
        speaker_id,
    )
    return [
        SpeakerInstitutionConflict(
            institution_id=conflict.institution.id,
            kind_id=conflict.kind.id,
        )
        for conflict in conflicts
    ]


@speakers_router.put(
    "/{speaker_id}/institution-conflicts/{institution_id}/{kind_id}",
    status_code=http.HTTPStatus.CREATED,
    response_class=Response,
    responses=not_found_response("speaker, institution, or kind of conflict")
    | {http.HTTPStatus.NO_CONTENT: {"description": "Already recorded"}},
)
async def put_institution_conflict(
    speaker_id: PositiveInt64,
    institution_id: PositiveInt64,
    kind_id: PositiveInt64,
    response: Response,
    session: SessionDep,
) -> None:
    """Record a speaker's conflict with an institution, such as one that they have left.

    It is a conflict with every judge who is from the institution, or who has a
    conflict with it too.
    """
    db_speaker = await crud.get_speaker(session, speaker_id)
    if db_speaker is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")

    try:
        recorded_id = await conflict_crud.record_speaker_institution_conflict(
            session,
            speaker_id,
            institution_id,
            kind_id,
        )
    except TabbitInstitutionNotFoundError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Institution not found.",
        ) from exc
    except TabbitConflictKindNotFoundError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Kind of conflict not found.",
        ) from exc
    if recorded_id is None:
        response.status_code = http.HTTPStatus.NO_CONTENT


@speakers_router.delete(
    "/{speaker_id}/institution-conflicts/{institution_id}/{kind_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("conflict"),
)
async def delete_institution_conflict(
    speaker_id: PositiveInt64,
    institution_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Remove a speaker's conflict with an institution."""
    removed_id = await conflict_crud.remove_speaker_institution_conflict(
        session,
        speaker_id,
        institution_id,
        kind_id,
    )
    if removed_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Conflict not found.")


@speakers_router.get("")
async def list_speakers(
    query: Annotated[ListSpeakersQuery, Query()],
    session: SessionDep,
) -> list[Speaker]:
    """List speakers with optional filtering and pagination."""
    db_query = db_schemas.ListSpeakersQuery(**query.model_dump())
    db_speakers = await crud.list_speakers(session, db_query)
    return [Speaker.model_validate(db_speaker) for db_speaker in db_speakers]
