"""HTTP API endpoints for ballots."""

import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import ballot as crud
from tabbit.database.schemas.ballot import BallotCreate as DBBallotCreate
from tabbit.database.schemas.ballot import ListBallotsQuery as DBListBallotsQuery
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.ballot import Ballot
from tabbit.http.api.schemas.ballot import BallotCreate
from tabbit.http.api.schemas.ballot import BallotID
from tabbit.http.api.schemas.ballot import ListBallotsQuery

logger = logging.getLogger(__name__)

ballots_router: Final = APIRouter(
    prefix="/ballot",
    tags=[Tags.BALLOT],
)


@ballots_router.post(
    "/create",
    responses=conflict_response("The debate or judge does not exist"),
)
async def create_ballot(
    ballot: BallotCreate,
    session: SessionDep,
) -> BallotID:
    """Create a ballot."""
    db_ballot = DBBallotCreate(**ballot.model_dump())
    ballot_id = await crud.create_ballot(session, db_ballot)
    logger.info("Created ballot.", extra={"ballot_id": ballot_id})
    return BallotID(id=ballot_id)


@ballots_router.get(
    "/{ballot_id}",
    responses=not_found_response("ballot"),
)
async def get_ballot(
    ballot_id: int,
    session: SessionDep,
) -> Ballot:
    """Get a ballot using its ID."""
    db_ballot = await crud.get_ballot(session, ballot_id)
    if db_ballot is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot not found.")

    logger.info("Got ballot by ID.", extra={"ballot_id": ballot_id})
    return Ballot.model_validate(db_ballot)


@ballots_router.delete(
    "/{ballot_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("ballot"),
)
async def delete_ballot(
    ballot_id: int,
    session: SessionDep,
) -> None:
    """Delete an existing ballot."""
    deleted_id = await crud.delete_ballot(session, ballot_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot not found.")

    logger.info("Deleted ballot by ID.", extra={"ballot_id": ballot_id})


@ballots_router.get("/")
async def list_ballots(
    query: Annotated[ListBallotsQuery, Query()],
    session: SessionDep,
) -> list[Ballot]:
    """List ballots with optional filtering and pagination."""
    db_query = DBListBallotsQuery(**query.model_dump())
    db_ballots = await crud.list_ballots(session, db_query)
    logger.info("Listed ballots.", extra={"query": query})
    return [Ballot.model_validate(db_ballot) for db_ballot in db_ballots]
