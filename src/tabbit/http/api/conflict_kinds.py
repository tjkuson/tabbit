import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import conflict_kind as crud
from tabbit.database.operations.conflict_kind import TabbitConflictKindInUseError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNameTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import conflict_kind as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import ConflictKindInUse
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.conflict_kind import ConflictKind
from tabbit.http.api.schemas.conflict_kind import ConflictKindCreate
from tabbit.http.api.schemas.conflict_kind import ConflictKindPatch
from tabbit.http.api.schemas.conflict_kind import ListConflictKindsQuery
from tabbit.http.api.schemas.fields import PositiveInt64

conflict_kinds_router: Final = APIRouter(
    prefix="/conflict-kinds",
    tags=[Tags.CONFLICT_KIND],
)


@conflict_kinds_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        "A kind of conflict with this name already exists in this tournament, "
        "or the tournament does not exist",
        NameTaken,
        TournamentNotFound,
    ),
)
async def create_conflict_kind(
    request: Request,
    response: Response,
    kind: ConflictKindCreate,
    session: SessionDep,
) -> ConflictKind:
    """Create a kind of conflict."""
    kind_create = db_schemas.ConflictKindCreate(
        tournament_id=kind.tournament_id,
        name=kind.name,
        level=kind.level,
    )
    try:
        db_kind = await crud.create_conflict_kind(session, kind_create)
    except TabbitConflictKindNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_conflict_kind", kind_id=db_kind.id)
    )
    return ConflictKind.model_validate(db_kind)


@conflict_kinds_router.get(
    "/{kind_id}",
    responses=not_found_response("kind of conflict"),
)
async def get_conflict_kind(
    kind_id: PositiveInt64,
    session: SessionDep,
) -> ConflictKind:
    """Get a kind of conflict using its ID."""
    db_kind = await crud.get_conflict_kind(session, kind_id)
    if db_kind is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Kind of conflict not found.")

    return ConflictKind.model_validate(db_kind)


@conflict_kinds_router.delete(
    "/{kind_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("kind of conflict")
    | conflict_response("A recorded conflict is of this kind", ConflictKindInUse),
)
async def delete_conflict_kind(
    kind_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a kind of conflict that is not in use."""
    try:
        deleted_id = await crud.delete_conflict_kind(session, kind_id)
    except TabbitConflictKindInUseError as exc:
        raise RefusalError(ConflictKindInUse()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Kind of conflict not found.")


@conflict_kinds_router.patch(
    "/{kind_id}",
    responses=not_found_response("kind of conflict")
    | conflict_response(
        "A kind of conflict with this name already exists in this tournament",
        NameTaken,
    ),
)
async def patch_conflict_kind(
    kind_id: PositiveInt64,
    kind_patch: ConflictKindPatch,
    session: SessionDep,
) -> ConflictKind:
    """Patch an existing kind of conflict."""
    db_patch = db_schemas.ConflictKindPatch(**kind_patch.model_dump())
    try:
        db_kind = await crud.patch_conflict_kind(session, kind_id, db_patch)
    except TabbitConflictKindNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    if db_kind is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Kind of conflict not found.")

    return ConflictKind.model_validate(db_kind)


@conflict_kinds_router.get("")
async def list_conflict_kinds(
    query: Annotated[ListConflictKindsQuery, Query()],
    session: SessionDep,
) -> list[ConflictKind]:
    """List kinds of conflict with optional filtering and pagination."""
    db_query = db_schemas.ListConflictKindsQuery(**query.model_dump())
    db_kinds = await crud.list_conflict_kinds(session, db_query)
    return [ConflictKind.model_validate(db_kind) for db_kind in db_kinds]
