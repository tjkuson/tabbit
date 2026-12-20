import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import conflict_kind as conflict_kind_crud
from tabbit.database.operations import institution as institution_crud
from tabbit.database.operations import judge as crud
from tabbit.database.operations import speaker as speaker_crud
from tabbit.database.schemas import judge as db_schemas
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitJudgeOnDebateError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import JudgeOnDebate
from tabbit.http.api.problems import MissingOrInUse
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.conflict import InstitutionConflict
from tabbit.http.api.schemas.conflict import SpeakerConflict
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import Judge
from tabbit.http.api.schemas.judge import JudgeCreate
from tabbit.http.api.schemas.judge import JudgePatch
from tabbit.http.api.schemas.judge import ListJudgesQuery

judges_router: Final = APIRouter(
    prefix="/judges",
    tags=[Tags.JUDGE],
)


@judges_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        "The tournament does not exist, or the institution is not in it",
        MissingOrInUse,
    ),
)
async def create_judge(
    request: Request,
    response: Response,
    judge: JudgeCreate,
    session: SessionDep,
) -> Judge:
    """Create a judge."""
    judge_create = db_schemas.JudgeCreate(
        tournament_id=judge.tournament_id,
        institution_id=judge.institution_id,
        name=judge.name,
        highest_role=judge.highest_role,
        base_score=judge.base_score,
    )
    db_judge = await crud.create_judge(session, judge_create)
    response.headers["Location"] = str(
        request.url_for("get_judge", judge_id=db_judge.id)
    )
    return Judge.model_validate(db_judge)


@judges_router.get(
    "/{judge_id}",
    responses=not_found_response("judge"),
)
async def get_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> Judge:
    """Get a judge using its ID."""
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return Judge.model_validate(db_judge)


@judges_router.delete(
    "/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("judge")
    | conflict_response("The judge is on a debate", JudgeOnDebate),
)
async def delete_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a judge who is not on any debate."""
    try:
        deleted_id = await crud.delete_judge(session, judge_id)
    except TabbitJudgeOnDebateError as exc:
        raise RefusalError(JudgeOnDebate()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")


@judges_router.patch(
    "/{judge_id}",
    responses=not_found_response("judge")
    | conflict_response(
        "The institution is not in the judge's tournament",
        MissingOrInUse,
    ),
)
async def patch_judge(
    judge_id: PositiveInt64,
    judge_patch: JudgePatch,
    session: SessionDep,
) -> Judge:
    """Patch an existing judge."""
    db_patch = db_schemas.JudgePatch(**judge_patch.model_dump())
    db_judge = await crud.patch_judge(session, judge_id, db_patch)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return Judge.model_validate(db_judge)


@judges_router.get(
    "/{judge_id}/institution-conflicts",
    responses=not_found_response("judge"),
)
async def list_institution_conflicts(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[InstitutionConflict]:
    """List the conflicts that were recorded between a judge and institutions.

    The tournament's rule covers the institution that they are from, so it is not here.
    """
    db_judge = await crud.get_judge_details(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return [
        InstitutionConflict(
            institution_id=conflict.institution.id,
            kind_id=conflict.kind.id,
        )
        for conflict in db_judge.institution_conflicts
    ]


@judges_router.put(
    "/{judge_id}/institution-conflicts/{institution_id}/{kind_id}",
    status_code=http.HTTPStatus.CREATED,
    response_class=Response,
    responses=not_found_response("judge, institution, or kind of conflict")
    | {http.HTTPStatus.NO_CONTENT: {"description": "Already recorded"}},
)
async def put_institution_conflict(
    judge_id: PositiveInt64,
    institution_id: PositiveInt64,
    kind_id: PositiveInt64,
    response: Response,
    session: SessionDep,
) -> None:
    """Record a judge's conflict with every speaker from an institution."""
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")
    institution = await institution_crud.get_institution(session, institution_id)
    if institution is None or institution.tournament_id != db_judge.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Institution not found.")
    kind = await conflict_kind_crud.get_conflict_kind(session, kind_id)
    if kind is None or kind.tournament_id != db_judge.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Kind of conflict not found.")

    recorded_id = await conflict_crud.record_institution_conflict(
        session,
        judge_id,
        institution_id,
        kind_id,
    )
    if recorded_id is None:
        response.status_code = http.HTTPStatus.NO_CONTENT


@judges_router.delete(
    "/{judge_id}/institution-conflicts/{institution_id}/{kind_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("conflict"),
)
async def delete_institution_conflict(
    judge_id: PositiveInt64,
    institution_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Remove a judge's conflict with every speaker from an institution."""
    removed_id = await conflict_crud.remove_institution_conflict(
        session,
        judge_id,
        institution_id,
        kind_id,
    )
    if removed_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Conflict not found.")


@judges_router.get(
    "/{judge_id}/speaker-conflicts",
    responses=not_found_response("judge"),
)
async def list_speaker_conflicts(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[SpeakerConflict]:
    """List the conflicts that were recorded between a judge and single speakers."""
    db_judge = await crud.get_judge_details(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return [
        SpeakerConflict(speaker_id=conflict.speaker.id, kind_id=conflict.kind.id)
        for conflict in db_judge.speaker_conflicts
    ]


@judges_router.put(
    "/{judge_id}/speaker-conflicts/{speaker_id}/{kind_id}",
    status_code=http.HTTPStatus.CREATED,
    response_class=Response,
    responses=not_found_response("judge, speaker, or kind of conflict")
    | {http.HTTPStatus.NO_CONTENT: {"description": "Already recorded"}},
)
async def put_speaker_conflict(
    judge_id: PositiveInt64,
    speaker_id: PositiveInt64,
    kind_id: PositiveInt64,
    response: Response,
    session: SessionDep,
) -> None:
    """Record a judge's conflict with one speaker."""
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")
    speaker = await speaker_crud.get_speaker(session, speaker_id)
    if speaker is None or speaker.tournament_id != db_judge.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.")
    kind = await conflict_kind_crud.get_conflict_kind(session, kind_id)
    if kind is None or kind.tournament_id != db_judge.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Kind of conflict not found.")

    recorded_id = await conflict_crud.record_speaker_conflict(
        session,
        judge_id,
        speaker_id,
        kind_id,
    )
    if recorded_id is None:
        response.status_code = http.HTTPStatus.NO_CONTENT


@judges_router.delete(
    "/{judge_id}/speaker-conflicts/{speaker_id}/{kind_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("conflict"),
)
async def delete_speaker_conflict(
    judge_id: PositiveInt64,
    speaker_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Remove a judge's conflict with one speaker."""
    removed_id = await conflict_crud.remove_speaker_conflict(
        session,
        judge_id,
        speaker_id,
        kind_id,
    )
    if removed_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Conflict not found.")


@judges_router.get("")
async def list_judges(
    query: Annotated[ListJudgesQuery, Query()],
    session: SessionDep,
) -> list[Judge]:
    """List judges with optional filtering and pagination."""
    db_query = db_schemas.ListJudgesQuery(**query.model_dump())
    db_judges = await crud.list_judges(session, db_query)
    return [Judge.model_validate(db_judge) for db_judge in db_judges]
