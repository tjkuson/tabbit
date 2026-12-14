import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from pydantic import MISSING

from tabbit.database.operations import debate as crud
from tabbit.database.schemas.debate import ListDebatesQuery as DBListDebatesQuery
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.debate import DebateCreate
from tabbit.http.api.schemas.debate import DebateID
from tabbit.http.api.schemas.debate import DebatePatch
from tabbit.http.api.schemas.debate import ListDebatesQuery
from tabbit.sentinel import Unset

logger = logging.getLogger(__name__)

debates_router: Final = APIRouter(
    prefix="/debate",
    tags=[Tags.DEBATE],
)


@debates_router.post(
    "/create",
    responses=conflict_response("Database constraint violated"),
)
async def create_debate(
    debate: DebateCreate,
    session: SessionDep,
) -> DebateID:
    """Create a debate."""
    debate_id = await crud.create_debate(session, debate.round_id)
    logger.info("Created debate.", extra={"debate_id": debate_id})
    return DebateID(id=debate_id)


@debates_router.get(
    "/{debate_id}",
    responses=not_found_response("debate"),
)
async def get_debate(
    debate_id: int,
    session: SessionDep,
) -> Debate:
    """Get a debate using its ID."""
    db_debate = await crud.get_debate(session, debate_id)
    if db_debate is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    logger.info("Got debate by ID.", extra={"debate_id": debate_id})
    return Debate.model_validate(db_debate)


@debates_router.delete(
    "/{debate_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("debate"),
)
async def delete_debate(
    debate_id: int,
    session: SessionDep,
) -> None:
    """Delete an existing debate."""
    deleted_id = await crud.delete_debate(session, debate_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    logger.info("Deleted debate by ID.", extra={"debate_id": debate_id})


@debates_router.patch(
    "/{debate_id}",
    responses=not_found_response("debate")
    | conflict_response("Referenced resource does not exist"),
)
async def patch_debate(
    debate_id: int,
    debate_patch: DebatePatch,
    session: SessionDep,
) -> Debate:
    """Patch an existing debate."""
    round_id = Unset if debate_patch.round_id is MISSING else debate_patch.round_id
    db_debate = await crud.patch_debate(
        session,
        debate_id,
        round_id=round_id,
    )
    if db_debate is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    logger.info(
        "Patched debate.",
        extra={"debate_patch": debate_patch},
    )
    return Debate.model_validate(db_debate)


@debates_router.get("/")
async def list_debates(
    query: Annotated[ListDebatesQuery, Query()],
    session: SessionDep,
) -> list[Debate]:
    """List debates with optional filtering and pagination."""
    db_query = DBListDebatesQuery(**query.model_dump())
    db_debates = await crud.list_debates(session, db_query)
    logger.info("Listed debates.", extra={"query": query})
    return [Debate.model_validate(db_debate) for db_debate in db_debates]
