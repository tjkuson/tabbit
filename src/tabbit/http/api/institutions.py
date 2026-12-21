import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import institution as crud
from tabbit.database.operations.institution import TabbitInstitutionInUseError
from tabbit.database.operations.institution import TabbitInstitutionNameTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import institution as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import InstitutionInUse
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.institution import Institution
from tabbit.http.api.schemas.institution import InstitutionCreate
from tabbit.http.api.schemas.institution import InstitutionPatch
from tabbit.http.api.schemas.institution import ListInstitutionsQuery

institutions_router: Final = APIRouter(
    prefix="/institutions",
    tags=[Tags.INSTITUTION],
)


@institutions_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        "An institution with this name already exists in this tournament, "
        "or the tournament does not exist",
        NameTaken,
        TournamentNotFound,
    ),
)
async def create_institution(
    request: Request,
    response: Response,
    institution: InstitutionCreate,
    session: SessionDep,
) -> Institution:
    """Create an institution."""
    institution_create = db_schemas.InstitutionCreate(
        tournament_id=institution.tournament_id,
        name=institution.name,
    )
    try:
        db_institution = await crud.create_institution(session, institution_create)
    except TabbitInstitutionNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_institution", institution_id=db_institution.id)
    )
    return Institution.model_validate(db_institution)


@institutions_router.get(
    "/{institution_id}",
    responses=not_found_response("institution"),
)
async def get_institution(
    institution_id: PositiveInt64,
    session: SessionDep,
) -> Institution:
    """Get an institution using its ID."""
    db_institution = await crud.get_institution(session, institution_id)
    if db_institution is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Institution not found.")

    return Institution.model_validate(db_institution)


@institutions_router.delete(
    "/{institution_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("institution")
    | conflict_response(
        "A speaker or judge is from the institution, or has a conflict with it",
        InstitutionInUse,
    ),
)
async def delete_institution(
    institution_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an institution that no speaker or judge has a link to."""
    try:
        deleted_id = await crud.delete_institution(session, institution_id)
    except TabbitInstitutionInUseError as exc:
        raise RefusalError(InstitutionInUse()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Institution not found.")


@institutions_router.patch(
    "/{institution_id}",
    responses=not_found_response("institution")
    | conflict_response(
        "An institution with this name already exists in this tournament",
        NameTaken,
    ),
)
async def patch_institution(
    institution_id: PositiveInt64,
    institution_patch: InstitutionPatch,
    session: SessionDep,
) -> Institution:
    """Patch an existing institution."""
    db_patch = db_schemas.InstitutionPatch(**institution_patch.model_dump())
    try:
        db_institution = await crud.patch_institution(session, institution_id, db_patch)
    except TabbitInstitutionNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    if db_institution is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Institution not found.")

    return Institution.model_validate(db_institution)


@institutions_router.get("")
async def list_institutions(
    query: Annotated[ListInstitutionsQuery, Query()],
    session: SessionDep,
) -> list[Institution]:
    """List institutions with optional filtering and pagination."""
    db_query = db_schemas.ListInstitutionsQuery(**query.model_dump())
    db_institutions = await crud.list_institutions(session, db_query)
    return [
        Institution.model_validate(db_institution) for db_institution in db_institutions
    ]
