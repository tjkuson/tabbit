"""HTTP API endpoints for ballot team score."""

import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import ballot_team_score as crud
from tabbit.database.schemas.ballot_team_score import (
    BallotTeamScoreCreate as DBBallotTeamScoreCreate,
)
from tabbit.database.schemas.ballot_team_score import (
    ListBallotTeamScoreQuery as DBListBallotTeamScoreQuery,
)
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.ballot_team_score import BallotTeamScore
from tabbit.http.api.schemas.ballot_team_score import BallotTeamScoreCreate
from tabbit.http.api.schemas.ballot_team_score import BallotTeamScoreID
from tabbit.http.api.schemas.ballot_team_score import ListBallotTeamScoreQuery

logger = logging.getLogger(__name__)

ballot_team_score_router: Final = APIRouter(
    prefix="/ballot-team-score",
    tags=[Tags.BALLOT_TEAM_SCORE],
)


@ballot_team_score_router.post(
    "/create",
    responses=conflict_response(
        "The team already has a score for this ballot, "
        "or the team or ballot does not exist"
    ),
)
async def create_ballot_team_score(
    ballot_team_score: BallotTeamScoreCreate,
    session: SessionDep,
) -> BallotTeamScoreID:
    """Create ballot team score."""
    db_ballot_team_score = DBBallotTeamScoreCreate(**ballot_team_score.model_dump())
    ballot_team_score_id = await crud.create_ballot_team_score(
        session,
        db_ballot_team_score,
    )
    logger.info(
        "Created ballot team score.",
        extra={"ballot_team_score_id": ballot_team_score_id},
    )
    return BallotTeamScoreID(id=ballot_team_score_id)


@ballot_team_score_router.get(
    "/{ballot_team_score_id}",
    responses=not_found_response("ballot team score"),
)
async def get_ballot_team_score(
    ballot_team_score_id: int,
    session: SessionDep,
) -> BallotTeamScore:
    """Get ballot team score using its ID."""
    db_ballot_team_score = await crud.get_ballot_team_score(
        session,
        ballot_team_score_id,
    )
    if db_ballot_team_score is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot team score not found.")

    logger.info(
        "Got ballot team score by ID.",
        extra={"ballot_team_score_id": ballot_team_score_id},
    )
    return BallotTeamScore.model_validate(db_ballot_team_score)


@ballot_team_score_router.delete(
    "/{ballot_team_score_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("ballot team score"),
)
async def delete_ballot_team_score(
    ballot_team_score_id: int,
    session: SessionDep,
) -> None:
    """Delete existing ballot team score."""
    deleted_id = await crud.delete_ballot_team_score(session, ballot_team_score_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot team score not found.")

    logger.info(
        "Deleted ballot team score by ID.",
        extra={"ballot_team_score_id": ballot_team_score_id},
    )


@ballot_team_score_router.get("/")
async def list_ballot_team_score(
    query: Annotated[ListBallotTeamScoreQuery, Query()],
    session: SessionDep,
) -> list[BallotTeamScore]:
    """List ballot team scores with optional filtering and pagination."""
    db_query = DBListBallotTeamScoreQuery(**query.model_dump())
    db_ballot_team_scores = await crud.list_ballot_team_score(session, db_query)
    logger.info("Listed ballot team scores.", extra={"query": query})
    return [BallotTeamScore.model_validate(db_bts) for db_bts in db_ballot_team_scores]
