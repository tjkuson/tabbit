"""HTTP API endpoints for ballots."""

import http
import logging
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from tabbit.database.operations import ballot as crud
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.ballot import Ballot
from tabbit.http.api.schemas.fields import PositiveInt64

logger = logging.getLogger(__name__)

ballots_router: Final = APIRouter(
    prefix="/debate/{debate_id}/ballot",
    tags=[Tags.BALLOT],
)


@ballots_router.put(
    "",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("debate")
    | conflict_response("A speaker is not on the team that they spoke for")
    | {http.HTTPStatus.CREATED: {"description": "The debate had no ballot."}},
)
async def put_ballot(
    debate_id: PositiveInt64,
    ballot: Ballot,
    session: SessionDep,
) -> Response:
    """Save the ballot for a debate, replacing any earlier one."""
    replaced = await crud.save_ballot(session, debate_id, ballot.to_domain())
    if replaced is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    logger.info("Saved ballot.", extra={"debate_id": debate_id})
    return Response(
        status_code=http.HTTPStatus.NO_CONTENT if replaced else http.HTTPStatus.CREATED,
    )


@ballots_router.get(
    "",
    responses=not_found_response("ballot"),
)
async def get_ballot(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> Ballot:
    """Get the ballot for a debate."""
    ballot = await crud.get_ballot(session, debate_id)
    if ballot is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot not found.")

    logger.info("Got ballot.", extra={"debate_id": debate_id})
    return Ballot.from_domain(ballot)
