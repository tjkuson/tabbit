"""HTTP API endpoints for motions."""

import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import motion as crud
from tabbit.database.schemas import motion as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.motion import ListMotionsQuery
from tabbit.http.api.schemas.motion import Motion
from tabbit.http.api.schemas.motion import MotionCreate
from tabbit.http.api.schemas.motion import MotionID
from tabbit.http.api.schemas.motion import MotionPatch

logger = logging.getLogger(__name__)

motions_router: Final = APIRouter(
    prefix="/motion",
    tags=[Tags.MOTION],
)


@motions_router.post(
    "/create",
    responses=conflict_response("The round does not exist"),
)
async def create_motion(
    motion: MotionCreate,
    session: SessionDep,
) -> MotionID:
    """Create a motion."""
    db_motion = db_schemas.MotionCreate(**motion.model_dump())
    motion_id = await crud.create_motion(session, db_motion)
    logger.info("Created motion.", extra={"motion_id": motion_id})
    return MotionID(id=motion_id)


@motions_router.get(
    "/{motion_id}",
    responses=not_found_response("motion"),
)
async def get_motion(
    motion_id: PositiveInt64,
    session: SessionDep,
) -> Motion:
    """Get a motion using its ID."""
    db_motion = await crud.get_motion(session, motion_id)
    if db_motion is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Motion not found.")

    logger.info("Got motion by ID.", extra={"motion_id": motion_id})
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
    """Delete an existing motion."""
    deleted_id = await crud.delete_motion(session, motion_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Motion not found.")

    logger.info("Deleted motion by ID.", extra={"motion_id": motion_id})


@motions_router.patch(
    "/{motion_id}",
    responses=not_found_response("motion"),
)
async def patch_motion(
    motion_id: PositiveInt64,
    motion_patch: MotionPatch,
    session: SessionDep,
) -> Motion:
    """Patch an existing motion."""
    patch_data = motion_patch.model_dump()
    db_patch = db_schemas.MotionPatch(**patch_data)
    db_motion = await crud.patch_motion(session, motion_id, db_patch)
    if db_motion is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Motion not found.")

    logger.info(
        "Patched motion.",
        extra={"motion_patch": motion_patch},
    )
    return Motion.model_validate(db_motion)


@motions_router.get("/")
async def list_motions(
    query: Annotated[ListMotionsQuery, Query()],
    session: SessionDep,
) -> list[Motion]:
    """List motions with optional filtering and pagination."""
    db_query = db_schemas.ListMotionsQuery(**query.model_dump())
    db_motions = await crud.list_motions(session, db_query)
    logger.info("Listed motions.", extra={"query": query})
    return [Motion.model_validate(db_motion) for db_motion in db_motions]
