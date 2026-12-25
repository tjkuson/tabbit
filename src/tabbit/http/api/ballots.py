import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import Body
from fastapi import HTTPException
from fastapi import Response

from tabbit.database.operations import ballot as crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations.ballot import TabbitBallotChangedError
from tabbit.database.operations.ballot import TabbitSpeakerNotOnTeamError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import DecidedEliminationDebate
from tabbit.debating.british_parliamentary import DecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import TabbitAdvancingCountError
from tabbit.debating.british_parliamentary import TabbitBallotKindError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import AdvancingCountMismatch
from tabbit.http.api.problems import BallotChanged
from tabbit.http.api.problems import BallotKindMismatch
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SpeakerNotOnTeam
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.ballot import Ballot
from tabbit.http.api.schemas.ballot import ballot_from_domain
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
        BallotKindMismatch,
        BallotChanged,
        SpeakerNotOnTeam,
        AdvancingCountMismatch,
        LaterRoundDrawn,
    )
    | {http.HTTPStatus.CREATED: {"description": "The debate had no ballot."}},
)
async def put_ballot(
    debate_id: PositiveInt64,
    ballot: Annotated[Ballot, Body()],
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
    except TabbitBallotKindError as exc:
        raise RefusalError(BallotKindMismatch()) from exc
    except TabbitBallotChangedError as exc:
        raise RefusalError(BallotChanged()) from exc
    except TabbitSpeakerNotOnTeamError as exc:
        raise RefusalError(SpeakerNotOnTeam()) from exc
    except TabbitAdvancingCountError as exc:
        refusal = AdvancingCountMismatch(advancing_count=exc.advancing_count)
        raise RefusalError(refusal) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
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
    details = await debate_crud.get_debate_details(session, debate_id)
    if details is None or not isinstance(
        details.debate,
        DecidedPreliminaryDebate | DecidedEliminationDebate,
    ):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Ballot not found.")

    return ballot_from_domain(details.debate.ballot, details.ballot_revision)
