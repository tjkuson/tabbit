import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import Body
from fastapi import HTTPException
from fastapi import Query
from fastapi import Response

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import result as crud
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.session import SessionDep
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.positions import TabbitTeamNotInDebateError
from tabbit.debating.results import TabbitAdvancingCountError
from tabbit.debating.results import TabbitJudgesWithoutBallotError
from tabbit.debating.results import TabbitJudgesWithoutVoteError
from tabbit.debating.results import TabbitResultKindError
from tabbit.debating.results import TabbitSidesNotSetError
from tabbit.debating.results import TabbitSpeakerNotOnTeamError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.debating.wsdc import TabbitNoWinnerError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import AdvancingCountMismatch
from tabbit.http.api.problems import DebateChanged
from tabbit.http.api.problems import DebateHasFeedback
from tabbit.http.api.problems import DebateWithoutWinner
from tabbit.http.api.problems import JudgesWithoutBallot
from tabbit.http.api.problems import JudgesWithoutVote
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import ResultKindMismatch
from tabbit.http.api.problems import SidesNotSet
from tabbit.http.api.problems import SpeakerNotOnTeam
from tabbit.http.api.problems import TeamsNotInDebate
from tabbit.http.api.problems import TeamWithdrew
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.result import Result
from tabbit.http.api.schemas.result import result_from_domain

results_router: Final = APIRouter(
    prefix="/debates/{debate_id}/result",
    tags=[Tags.RESULT],
)


@results_router.put(
    "",
    responses=not_found_response("debate")
    | conflict_response(
        ResultKindMismatch,
        TeamWithdrew,
        SidesNotSet,
        TeamsNotInDebate,
        DebateChanged,
        SpeakerNotOnTeam,
        JudgesWithoutVote,
        JudgesWithoutBallot,
        DebateHasFeedback,
        AdvancingCountMismatch,
        DebateWithoutWinner,
        LaterRoundDrawn,
    )
    | {
        http.HTTPStatus.CREATED: {
            "model": Result,
            "description": "The debate had no result.",
        },
    },
)
async def put_result(
    debate_id: PositiveInt64,
    result: Annotated[Result, Body()],
    response: Response,
    session: SessionDep,
) -> Result:
    """Save a debate's first result, or correct its latest one.

    Sending a result that is already saved changes nothing. A tournament's format
    decides which kinds of result its debates take.
    """
    details = await debate_crud.get_debate_details(session, debate_id)
    if details is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    if not details.has_result:
        response.status_code = http.HTTPStatus.CREATED
    try:
        await crud.save_result(
            session,
            details,
            result.to_domain(),
            revision=result.revision,
        )
    except TabbitResultKindError as exc:
        raise RefusalError(ResultKindMismatch()) from exc
    except TabbitTeamWithdrewError as exc:
        raise RefusalError(TeamWithdrew()) from exc
    except TabbitSidesNotSetError as exc:
        raise RefusalError(SidesNotSet()) from exc
    except TabbitTeamNotInDebateError as exc:
        raise RefusalError(TeamsNotInDebate()) from exc
    except TabbitDebateChangedError as exc:
        raise RefusalError(DebateChanged()) from exc
    except TabbitSpeakerNotOnTeamError as exc:
        raise RefusalError(SpeakerNotOnTeam()) from exc
    except TabbitJudgesWithoutVoteError as exc:
        raise RefusalError(JudgesWithoutVote(judge_ids=sorted(exc.judge_ids))) from exc
    except TabbitJudgesWithoutBallotError as exc:
        refusal = JudgesWithoutBallot(judge_ids=sorted(exc.judge_ids))
        raise RefusalError(refusal) from exc
    except TabbitDebateHasFeedbackError as exc:
        raise RefusalError(DebateHasFeedback()) from exc
    except TabbitNoWinnerError as exc:
        raise RefusalError(DebateWithoutWinner()) from exc
    except TabbitAdvancingCountError as exc:
        refusal = AdvancingCountMismatch(advancing_count=exc.advancing_count)
        raise RefusalError(refusal) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    return await get_result(debate_id, session)


@results_router.get(
    "",
    responses=not_found_response("result"),
)
async def get_result(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> Result:
    details = await debate_crud.get_debate_details(session, debate_id)
    if details is None or details.result is Undecided:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Result not found.")

    return result_from_domain(details.result, details.revision)


@results_router.delete(
    "",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("result")
    | conflict_response(DebateChanged, LaterRoundDrawn),
)
async def delete_result(
    debate_id: PositiveInt64,
    revision: Annotated[
        NonNegativeInt64,
        Query(description="The debate's `revision` when you read the result."),
    ],
    session: SessionDep,
) -> None:
    """Delete a result that was saved by mistake.

    The debate is then undecided, and nothing says which of its judges were absent.
    """
    details = await debate_crud.get_debate_details(session, debate_id)
    if details is None or not details.has_result:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Result not found.")

    try:
        await crud.delete_result(session, details, revision=revision)
    except TabbitDebateChangedError as exc:
        raise RefusalError(DebateChanged()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
