import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import round as crud
from tabbit.database.schemas import round as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.round import ListRoundsQuery
from tabbit.http.api.schemas.round import Round
from tabbit.http.api.schemas.round import RoundCreate
from tabbit.http.api.schemas.round import RoundID
from tabbit.http.api.schemas.round import RoundPatch

logger = logging.getLogger(__name__)

rounds_router: Final = APIRouter(
    prefix="/round",
    tags=[Tags.ROUND],
)


@rounds_router.post(
    "/create",
    responses=conflict_response(
        "A round with this sequence already exists in this tournament, "
        "or the tournament does not exist"
    ),
)
async def create_round(
    round_: RoundCreate,
    session: SessionDep,
) -> RoundID:
    """Create a round."""
    db_round = db_schemas.RoundCreate(**round_.model_dump())
    round_id = await crud.create_round(session, db_round)
    logger.info("Created round.", extra={"round_id": round_id})
    return RoundID(id=round_id)


@rounds_router.get(
    "/{round_id}",
    responses=not_found_response("round"),
)
async def get_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> Round:
    """Get a round using its ID."""
    db_round = await crud.get_round(session, round_id)
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    logger.info("Got round by ID.", extra={"round_id": round_id})
    return Round.model_validate(db_round)


@rounds_router.delete(
    "/{round_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round"),
)
async def delete_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an existing round."""
    deleted_id = await crud.delete_round(session, round_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    logger.info("Deleted round by ID.", extra={"round_id": round_id})


@rounds_router.patch(
    "/{round_id}",
    responses=not_found_response("round")
    | conflict_response("Round with this sequence already exists"),
)
async def patch_round(
    round_id: PositiveInt64,
    round_patch: RoundPatch,
    session: SessionDep,
) -> Round:
    """Patch an existing round."""
    patch_data = round_patch.model_dump()
    db_patch = db_schemas.RoundPatch(**patch_data)
    db_round = await crud.patch_round(session, round_id, db_patch)
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    logger.info(
        "Patched round.",
        extra={"round_patch": round_patch},
    )
    return Round.model_validate(db_round)


@rounds_router.get("/")
async def list_rounds(
    query: Annotated[ListRoundsQuery, Query()],
    session: SessionDep,
) -> list[Round]:
    """List rounds with optional filtering and pagination."""
    db_query = db_schemas.ListRoundsQuery(**query.model_dump())
    db_rounds = await crud.list_rounds(session, db_query)
    logger.info("Listed rounds.", extra={"query": query})
    return [Round.model_validate(db_round) for db_round in db_rounds]
