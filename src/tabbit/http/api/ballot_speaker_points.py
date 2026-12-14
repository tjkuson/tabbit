"""HTTP API endpoints for ballot speaker points."""

import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import ballot_speaker_points as crud
from tabbit.database.schemas.ballot_speaker_points import (
    BallotSpeakerPointsCreate as DBBallotSpeakerPointsCreate,
)
from tabbit.database.schemas.ballot_speaker_points import (
    ListBallotSpeakerPointsQuery as DBListBallotSpeakerPointsQuery,
)
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.ballot_speaker_points import BallotSpeakerPoints
from tabbit.http.api.schemas.ballot_speaker_points import BallotSpeakerPointsCreate
from tabbit.http.api.schemas.ballot_speaker_points import BallotSpeakerPointsID
from tabbit.http.api.schemas.ballot_speaker_points import ListBallotSpeakerPointsQuery

logger = logging.getLogger(__name__)

ballot_speaker_points_router: Final = APIRouter(
    prefix="/ballot-speaker-points",
    tags=[Tags.BALLOT_SPEAKER_POINTS],
)


@ballot_speaker_points_router.post(
    "/create",
    responses=conflict_response(
        "The speaker already has points for this ballot, "
        "or the speaker or ballot does not exist"
    ),
)
async def create_ballot_speaker_points(
    ballot_speaker_points: BallotSpeakerPointsCreate,
    session: SessionDep,
) -> BallotSpeakerPointsID:
    """Create ballot speaker points."""
    db_ballot_speaker_points = DBBallotSpeakerPointsCreate(
        **ballot_speaker_points.model_dump()
    )
    ballot_speaker_points_id = await crud.create_ballot_speaker_points(
        session,
        db_ballot_speaker_points,
    )
    logger.info(
        "Created ballot speaker points.",
        extra={"ballot_speaker_points_id": ballot_speaker_points_id},
    )
    return BallotSpeakerPointsID(id=ballot_speaker_points_id)


@ballot_speaker_points_router.get(
    "/{ballot_speaker_points_id}",
    responses=not_found_response("ballot speaker points"),
)
async def get_ballot_speaker_points(
    ballot_speaker_points_id: int,
    session: SessionDep,
) -> BallotSpeakerPoints:
    """Get ballot speaker points using its ID."""
    db_ballot_speaker_points = await crud.get_ballot_speaker_points(
        session,
        ballot_speaker_points_id,
    )
    if db_ballot_speaker_points is None:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Ballot speaker points not found.",
        )

    logger.info(
        "Got ballot speaker points by ID.",
        extra={"ballot_speaker_points_id": ballot_speaker_points_id},
    )
    return BallotSpeakerPoints.model_validate(db_ballot_speaker_points)


@ballot_speaker_points_router.delete(
    "/{ballot_speaker_points_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("ballot speaker points"),
)
async def delete_ballot_speaker_points(
    ballot_speaker_points_id: int,
    session: SessionDep,
) -> None:
    """Delete existing ballot speaker points."""
    deleted_id = await crud.delete_ballot_speaker_points(
        session,
        ballot_speaker_points_id,
    )
    if deleted_id is None:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Ballot speaker points not found.",
        )

    logger.info(
        "Deleted ballot speaker points by ID.",
        extra={"ballot_speaker_points_id": ballot_speaker_points_id},
    )


@ballot_speaker_points_router.get("/")
async def list_ballot_speaker_points(
    query: Annotated[ListBallotSpeakerPointsQuery, Query()],
    session: SessionDep,
) -> list[BallotSpeakerPoints]:
    """List ballot speaker points with optional filtering and pagination."""
    db_query = DBListBallotSpeakerPointsQuery(**query.model_dump())
    db_ballot_speaker_points = await crud.list_ballot_speaker_points(session, db_query)
    logger.info("Listed ballot speaker points.", extra={"query": query})
    return [
        BallotSpeakerPoints.model_validate(db_bsp)
        for db_bsp in db_ballot_speaker_points
    ]
