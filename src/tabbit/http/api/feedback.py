import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import feedback as crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations.debate import TabbitDebateNotFoundError
from tabbit.database.operations.debate import is_debate
from tabbit.database.operations.feedback import TabbitFeedbackAlreadyGivenError
from tabbit.database.operations.feedback import TabbitFeedbackNotTakenError
from tabbit.database.operations.feedback import TabbitGiverNotInDebateError
from tabbit.database.operations.feedback import TabbitJudgeNotOnDebateError
from tabbit.database.schemas import feedback as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import DebateNotFound
from tabbit.http.api.problems import FeedbackAlreadyGiven
from tabbit.http.api.problems import FeedbackNotTaken
from tabbit.http.api.problems import GiverNotInDebate
from tabbit.http.api.problems import JudgeNotOnDebate
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.feedback import Feedback
from tabbit.http.api.schemas.feedback import FeedbackCreate
from tabbit.http.api.schemas.feedback import FeedbackPatch
from tabbit.http.api.schemas.feedback import ListFeedbackQuery
from tabbit.http.api.schemas.feedback import MissingFeedback
from tabbit.http.api.schemas.feedback import PossibleFeedback
from tabbit.http.api.schemas.feedback import giver_from_domain
from tabbit.http.api.schemas.feedback import missing_feedback_from_schema
from tabbit.http.api.schemas.fields import PositiveInt64

feedback_router: Final = APIRouter(tags=[Tags.FEEDBACK])


@feedback_router.post(
    "/feedback",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        DebateNotFound,
        GiverNotInDebate,
        JudgeNotOnDebate,
        FeedbackNotTaken,
        FeedbackAlreadyGiven,
    ),
)
async def create_feedback(
    request: Request,
    response: Response,
    feedback: FeedbackCreate,
    session: SessionDep,
) -> Feedback:
    """Save the feedback that a team or a judge gives on a judge of their debate.

    The tournament's `feedback_expectations` say who can give it on whom.
    """
    try:
        piece = await crud.create_feedback(session, feedback.to_schema())
    except TabbitDebateNotFoundError as exc:
        raise RefusalError(DebateNotFound()) from exc
    except TabbitGiverNotInDebateError as exc:
        raise RefusalError(GiverNotInDebate()) from exc
    except TabbitJudgeNotOnDebateError as exc:
        raise RefusalError(JudgeNotOnDebate()) from exc
    except TabbitFeedbackNotTakenError as exc:
        raise RefusalError(FeedbackNotTaken()) from exc
    except TabbitFeedbackAlreadyGivenError as exc:
        raise RefusalError(FeedbackAlreadyGiven()) from exc
    response.headers["Location"] = str(
        request.url_for("get_feedback", feedback_id=piece.id),
    )
    return Feedback.from_schema(piece)


@feedback_router.get(
    "/feedback/{feedback_id}",
    responses=not_found_response("feedback"),
)
async def get_feedback(
    feedback_id: PositiveInt64,
    session: SessionDep,
) -> Feedback:
    piece = await crud.get_feedback(session, feedback_id)
    if piece is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")

    return Feedback.from_schema(piece)


@feedback_router.patch(
    "/feedback/{feedback_id}",
    responses=not_found_response("feedback"),
)
async def patch_feedback(
    feedback_id: PositiveInt64,
    feedback_patch: FeedbackPatch,
    session: SessionDep,
) -> Feedback:
    db_patch = db_schemas.FeedbackPatch(**feedback_patch.model_dump())
    piece = await crud.patch_feedback(session, feedback_id, db_patch)
    if piece is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")

    return Feedback.from_schema(piece)


@feedback_router.delete(
    "/feedback/{feedback_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("feedback"),
)
async def delete_feedback(
    feedback_id: PositiveInt64,
    session: SessionDep,
) -> None:
    deleted_id = await crud.delete_feedback(session, feedback_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")


@feedback_router.get("/feedback")
async def list_feedback(
    query: Annotated[ListFeedbackQuery, Query()],
    session: SessionDep,
) -> list[Feedback]:
    """List a tournament's feedback, in the order that the rounds are held.

    The debates of a round are in the order of the tournament's list of rooms.
    """
    db_query = db_schemas.ListFeedbackQuery(**query.model_dump())
    pieces = await crud.list_feedback(session, db_query)
    return [Feedback.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/debates/{debate_id}/possible-feedback",
    responses=not_found_response("debate"),
)
async def list_possible_feedback(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> list[PossibleFeedback]:
    """List who can still give feedback on whom in a debate.

    A form for entering feedback can offer these. The tournament takes each of them,
    whether or not it expects it, and none of them has been given.
    """
    if not await is_debate(session, debate_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    paths = await crud.list_possible_feedback(session, debate_id)
    return [
        PossibleFeedback(giver=giver_from_domain(path.giver), judge_id=path.judge_id)
        for path in paths
    ]


@feedback_router.get(
    "/rounds/{round_id}/missing-feedback",
    responses=not_found_response("round"),
)
async def list_missing_feedback(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[MissingFeedback]:
    """List the feedback that is owed in a round and has not been given.

    Feedback is owed once a debate in a preliminary round has its result. A team
    owes one piece, and none in a round with closed adjudication.
    """
    if await round_crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    missing = await crud.list_missing_feedback(session, round_id)
    return [missing_feedback_from_schema(owed) for owed in missing]
