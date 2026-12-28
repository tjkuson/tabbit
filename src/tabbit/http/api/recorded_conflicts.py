import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import conflict as crud
from tabbit.database.operations.conflict import TabbitConflictAlreadyRecordedError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.schemas import conflict as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import ConflictAlreadyRecorded
from tabbit.http.api.problems import ConflictKindNotFound
from tabbit.http.api.problems import InstitutionNotFound
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SpeakersNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.recorded_conflict import ListRecordedConflictsQuery
from tabbit.http.api.schemas.recorded_conflict import RecordedConflict
from tabbit.http.api.schemas.recorded_conflict import RecordedConflictCreate

recorded_conflicts_router: Final = APIRouter(
    prefix="/recorded-conflicts",
    tags=[Tags.CONFLICT],
)


@recorded_conflicts_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        JudgesNotFound,
        SpeakersNotFound,
        InstitutionNotFound,
        ConflictKindNotFound,
        ConflictAlreadyRecorded,
    ),
)
async def record_conflict(
    request: Request,
    response: Response,
    conflict: RecordedConflictCreate,
    session: SessionDep,
) -> RecordedConflict:
    """Record a conflict that a judge or a speaker has.

    `GET /tournaments/{tournament_id}/conflicts` says who should not judge whom as a
    result.
    """
    try:
        db_conflict = await crud.record_conflict(session, conflict.to_schema())
    except TabbitJudgesNotFoundError as exc:
        raise RefusalError(JudgesNotFound(judge_ids=sorted(exc.judge_ids))) from exc
    except TabbitSpeakersNotFoundError as exc:
        refusal = SpeakersNotFound(speaker_ids=sorted(exc.speaker_ids))
        raise RefusalError(refusal) from exc
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
    except TabbitConflictKindNotFoundError as exc:
        raise RefusalError(ConflictKindNotFound()) from exc
    except TabbitConflictAlreadyRecordedError as exc:
        raise RefusalError(ConflictAlreadyRecorded()) from exc
    response.headers["Location"] = str(
        request.url_for("get_recorded_conflict", conflict_id=db_conflict.id),
    )
    return RecordedConflict.from_schema(db_conflict)


@recorded_conflicts_router.get(
    "/{conflict_id}",
    responses=not_found_response("recorded conflict"),
)
async def get_recorded_conflict(
    conflict_id: PositiveInt64,
    session: SessionDep,
) -> RecordedConflict:
    db_conflict = await crud.get_recorded_conflict(session, conflict_id)
    if db_conflict is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Recorded conflict not found.")

    return RecordedConflict.from_schema(db_conflict)


@recorded_conflicts_router.delete(
    "/{conflict_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("recorded conflict"),
)
async def remove_conflict(
    conflict_id: PositiveInt64,
    session: SessionDep,
) -> None:
    removed_id = await crud.remove_conflict(session, conflict_id)
    if removed_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Recorded conflict not found.")


@recorded_conflicts_router.get("")
async def list_recorded_conflicts(
    query: Annotated[ListRecordedConflictsQuery, Query()],
    session: SessionDep,
) -> list[RecordedConflict]:
    """List a tournament's recorded conflicts, in the order they were recorded."""
    db_query = db_schemas.ListRecordedConflictsQuery(**query.model_dump())
    db_conflicts = await crud.list_recorded_conflicts(session, db_query)
    return [RecordedConflict.from_schema(db_conflict) for db_conflict in db_conflicts]
