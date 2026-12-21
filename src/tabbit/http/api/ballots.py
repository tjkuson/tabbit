"""HTTP API endpoints for ballots."""

import http
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from tabbit.database.operations import ballot as crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations.ballot import TabbitBallotChangedError
from tabbit.database.operations.ballot import TabbitSpeakerNotOnTeamError
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BallotChanged
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SpeakerNotOnTeam
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.ballot import Ballot
from tabbit.http.api.schemas.fields import PositiveInt64

ballots_router: Final = APIRouter(
    prefix="/debates/{debate_id}/ballot",
    tags=[Tags.BALLOT],
)


@ballots_router.put(
    "",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("debate")
    | conflict_response(
        "The debate's latest ballot has a different revision, or a speaker is not on "
        "the team that they spoke for",
        BallotChanged,
        SpeakerNotOnTeam,
    )
    | {http.HTTPStatus.CREATED: {"description": "The debate had no ballot."}},
)
async def put_ballot(
    debate_id: PositiveInt64,
    ballot: Ballot,
    session: SessionDep,
) -> Response:
    """Save a debate's first ballot, or correct its latest one.

    Sending a ballot that is already saved changes nothing.
    """
    details = await debate_crud.get_debate_details(session, debate_id)
    if details is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    try:
        await crud.save_ballot(
            session,
            details,
            ballot.to_domain(),
            revision=ballot.revision,
        )
    except TabbitBallotChangedError as exc:
        raise RefusalError(BallotChanged()) from exc
    except TabbitSpeakerNotOnTeamError as exc:
        raise RefusalError(SpeakerNotOnTeam()) from exc
    return Response(
        status_code=http.HTTPStatus.CREATED
        if details.ballot_revision == 0
        else http.HTTPStatus.NO_CONTENT,
    )


@ballots_router.get(
    "",
    responses=not_found_response("ballot"),
)
async def get_ballot(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> Ballot:
    """Get a debate's ballot."""
    details = await debate_crud.get_debate_details(session, debate_id)
    if details is None or not isinstance(details.debate, DecidedDebate):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot not found.")

    return Ballot.from_domain(details.debate.ballot, details.ballot_revision)
