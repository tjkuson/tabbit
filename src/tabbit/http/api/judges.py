import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import judge as crud
from tabbit.database.operations.conflict import TabbitSameJudgeError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.judge import TabbitJudgeOnDebateError
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import judge as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import InstitutionNotFound
from tabbit.http.api.problems import JudgeOnDebate
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SameJudge
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.conflict import JudgeInstitutionConflict
from tabbit.http.api.schemas.conflict import JudgeJudgeConflict
from tabbit.http.api.schemas.conflict import JudgeSpeakerConflict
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
        TournamentNotFound,
        InstitutionNotFound,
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
    try:
        db_judge = await crud.create_judge(session, judge_create)
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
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
        InstitutionNotFound,
    ),
)
async def patch_judge(
    judge_id: PositiveInt64,
    judge_patch: JudgePatch,
    session: SessionDep,
) -> Judge:
    """Patch an existing judge."""
    db_patch = db_schemas.JudgePatch(**judge_patch.model_dump())
    try:
        db_judge = await crud.patch_judge(session, judge_id, db_patch)
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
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
) -> list[JudgeInstitutionConflict]:
    """List the conflicts that were recorded between a judge and institutions.

    Being from an institution is not a recorded conflict, so it is not here. The
    tournament's rule covers it.
    """
    db_judge = await crud.get_judge_details(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return [
        JudgeInstitutionConflict(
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
    """Record a judge's conflict with an institution.

    It is a conflict with every speaker who is from the institution, or who has a
    conflict with it too. The judge also shares the institution with every other judge
    who is from it, or who has a conflict with it.
    """
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    try:
        recorded_id = await conflict_crud.record_judge_institution_conflict(
            session,
            judge_id,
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
    """Remove a judge's conflict with an institution."""
    removed_id = await conflict_crud.remove_judge_institution_conflict(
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
) -> list[JudgeSpeakerConflict]:
    """List the conflicts that were recorded between a judge and single speakers."""
    db_judge = await crud.get_judge_details(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return [
        JudgeSpeakerConflict(speaker_id=conflict.speaker.id, kind_id=conflict.kind.id)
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

    try:
        recorded_id = await conflict_crud.record_judge_speaker_conflict(
            session,
            judge_id,
            speaker_id,
            kind_id,
        )
    except TabbitSpeakersNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Speaker not found.") from exc
    except TabbitConflictKindNotFoundError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Kind of conflict not found.",
        ) from exc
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
    removed_id = await conflict_crud.remove_judge_speaker_conflict(
        session,
        judge_id,
        speaker_id,
        kind_id,
    )
    if removed_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Conflict not found.")


@judges_router.get(
    "/{judge_id}/judge-conflicts",
    responses=not_found_response("judge"),
)
async def list_judge_conflicts(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[JudgeJudgeConflict]:
    """List the conflicts that were recorded between a judge and other judges."""
    db_judge = await crud.get_judge_details(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    return [
        JudgeJudgeConflict(judge_id=conflict.judge.id, kind_id=conflict.kind.id)
        for conflict in db_judge.judge_conflicts
    ]


@judges_router.put(
    "/{judge_id}/judge-conflicts/{other_judge_id}/{kind_id}",
    status_code=http.HTTPStatus.CREATED,
    response_class=Response,
    responses=not_found_response("judge, other judge, or kind of conflict")
    | conflict_response("The two are the same judge", SameJudge)
    | {http.HTTPStatus.NO_CONTENT: {"description": "Already recorded"}},
)
async def put_judge_conflict(
    judge_id: PositiveInt64,
    other_judge_id: PositiveInt64,
    kind_id: PositiveInt64,
    response: Response,
    session: SessionDep,
) -> None:
    """Record a conflict between two judges, which each of them then has.

    It does not matter which of the two is given first.
    """
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    try:
        recorded_id = await conflict_crud.record_judge_judge_conflict(
            session,
            judge_id,
            other_judge_id,
            kind_id,
        )
    except TabbitSameJudgeError as exc:
        raise RefusalError(SameJudge()) from exc
    except TabbitJudgesNotFoundError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Other judge not found.",
        ) from exc
    except TabbitConflictKindNotFoundError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Kind of conflict not found.",
        ) from exc
    if recorded_id is None:
        response.status_code = http.HTTPStatus.NO_CONTENT


@judges_router.delete(
    "/{judge_id}/judge-conflicts/{other_judge_id}/{kind_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("conflict"),
)
async def delete_judge_conflict(
    judge_id: PositiveInt64,
    other_judge_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Remove a conflict between two judges, which neither of them then has."""
    removed_id = await conflict_crud.remove_judge_judge_conflict(
        session,
        judge_id,
        other_judge_id,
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
