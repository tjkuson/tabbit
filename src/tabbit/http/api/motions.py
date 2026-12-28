import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import motion as crud
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.schemas import motion as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoundNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.motion import ListMotionsQuery
from tabbit.http.api.schemas.motion import Motion
from tabbit.http.api.schemas.motion import MotionCreate
from tabbit.http.api.schemas.motion import MotionPatch

motions_router: Final = APIRouter(
    prefix="/motions",
    tags=[Tags.MOTION],
)


@motions_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response() | conflict_response(RoundNotFound),
)
async def create_motion(
    request: Request,
    response: Response,
    motion: MotionCreate,
    session: SessionDep,
) -> Motion:
    motion_create = db_schemas.MotionCreate(
        round_id=motion.round_id,
        text=motion.text,
        infoslide=motion.infoslide,
    )
    try:
        db_motion = await crud.create_motion(session, motion_create)
    except TabbitRoundNotFoundError as exc:
        raise RefusalError(RoundNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_motion", motion_id=db_motion.id)
    )
    return Motion.model_validate(db_motion)


@motions_router.get(
    "/{motion_id}",
    responses=not_found_response("motion"),
)
async def get_motion(
    motion_id: PositiveInt64,
    session: SessionDep,
) -> Motion:
    db_motion = await crud.get_motion(session, motion_id)
    if db_motion is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Motion not found.")

    return Motion.model_validate(db_motion)


@motions_router.delete(
    "/{motion_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("motion"),
)
async def delete_motion(
    motion_id: PositiveInt64,
    session: SessionDep,
) -> None:
    deleted_id = await crud.delete_motion(session, motion_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Motion not found.")


@motions_router.patch(
    "/{motion_id}",
    responses=not_found_response("motion"),
)
async def patch_motion(
    motion_id: PositiveInt64,
    motion_patch: MotionPatch,
    session: SessionDep,
) -> Motion:
    patch_data = motion_patch.model_dump()
    db_patch = db_schemas.MotionPatch(**patch_data)
    db_motion = await crud.patch_motion(session, motion_id, db_patch)
    if db_motion is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Motion not found.")

    return Motion.model_validate(db_motion)


@motions_router.get("")
async def list_motions(
    query: Annotated[ListMotionsQuery, Query()],
    session: SessionDep,
) -> list[Motion]:
    db_query = db_schemas.ListMotionsQuery(**query.model_dump())
    db_motions = await crud.list_motions(session, db_query)
    return [Motion.model_validate(db_motion) for db_motion in db_motions]
