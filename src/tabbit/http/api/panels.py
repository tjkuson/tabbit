import http
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException

from tabbit.database.operations import panel as crud
from tabbit.database.operations import proposal as proposal_crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations.proposal import TabbitProposalOutOfDateError
from tabbit.database.session import SessionDep
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import TabbitChairTakenError
from tabbit.debating.panels import TabbitConflictsNotAcceptedError
from tabbit.debating.panels import TabbitConflictsNotFoundError
from tabbit.debating.panels import TabbitJudgesElsewhereError
from tabbit.debating.panels import TabbitJudgesUnavailableError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import ChairTaken
from tabbit.http.api.problems import ConflictsNotAccepted
from tabbit.http.api.problems import ConflictsNotFound
from tabbit.http.api.problems import DebatesNotInDraw
from tabbit.http.api.problems import JudgesElsewhere
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import JudgesUnavailable
from tabbit.http.api.problems import ProposalOutOfDate
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.panel import AcceptedConflicts
from tabbit.http.api.schemas.panel import JudgeMoves
from tabbit.http.api.schemas.panel import JudgePlace
from tabbit.http.api.schemas.proposal import Proposal

panels_router: Final = APIRouter(tags=[Tags.PANEL])


@panels_router.get(
    "/rounds/{round_id}/draw/judges",
    responses=not_found_response("draw"),
)
async def list_judge_places(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[JudgePlace]:
    """List the tournament's judges, and where each one is in the round's draw."""
    if not await round_crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    places = await crud.list_judge_places(session, round_id)
    return [JudgePlace.from_schema(place) for place in places]


@panels_router.patch(
    "/rounds/{round_id}/draw/judges",
    responses=not_found_response("draw")
    | conflict_response(
        "A judge is not in the tournament, is not where their move starts, or is not "
        "available; a debate is not in the draw, or would have more than one chair; "
        "or the conflicts that the request accepts are not the ones that the judges "
        "have with the debates that they would join",
        JudgesNotFound,
        DebatesNotInDraw,
        JudgesElsewhere,
        ChairTaken,
        JudgesUnavailable,
        ConflictsNotAccepted,
        ConflictsNotFound,
    ),
)
async def move_judges(
    round_id: PositiveInt64,
    judge_moves: JudgeMoves,
    session: SessionDep,
) -> list[JudgePlace]:
    """Move judges on to, off, and between debates, all at the same time.

    If any judge cannot move, nobody does. A judge can have a role above their
    highest one, and a debate can be left without a chair. A judge who is not
    available can join only a debate that has a ballot.
    """
    if not await round_crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    try:
        await crud.move_judges(session, round_id, judge_moves.to_domain())
    except TabbitJudgesNotFoundError as exc:
        raise RefusalError(JudgesNotFound(judge_ids=sorted(exc.judge_ids))) from exc
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc
    except TabbitJudgesElsewhereError as exc:
        raise RefusalError(JudgesElsewhere.from_domain(exc.places)) from exc
    except TabbitChairTakenError as exc:
        raise RefusalError(ChairTaken(debate_ids=[*exc.debate_ids])) from exc
    except TabbitJudgesUnavailableError as exc:
        raise RefusalError(JudgesUnavailable(judge_ids=[*exc.judge_ids])) from exc
    except TabbitConflictsNotAcceptedError as exc:
        raise RefusalError(ConflictsNotAccepted.from_domain(exc.conflicts)) from exc
    except TabbitConflictsNotFoundError as exc:
        raise RefusalError(ConflictsNotFound(judge_ids=[*exc.judge_ids])) from exc

    places = await crud.list_judge_places(session, round_id)
    return [JudgePlace.from_schema(place) for place in places]


@panels_router.get(
    "/rounds/{round_id}/draw/judges/proposal",
    responses=not_found_response("draw"),
)
async def get_proposal(round_id: PositiveInt64, session: SessionDep) -> Proposal:
    """Propose a debate and a role for each judge who is free, without moving anyone.

    A judge is free if they are available and on no debate. To make the moves, send
    them back as they are with `POST`.
    """
    if not await round_crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    proposal = await proposal_crud.get_proposal(session, round_id)
    return Proposal.from_domain(proposal)


@panels_router.post(
    "/rounds/{round_id}/draw/judges/proposal",
    responses=not_found_response("draw")
    | conflict_response(
        "The request does not give the moves that are proposed now",
        ProposalOutOfDate,
    ),
)
async def make_proposed_moves(
    round_id: PositiveInt64,
    judge_moves: JudgeMoves,
    session: SessionDep,
) -> list[JudgePlace]:
    """Put the free judges on the debates that are proposed for them.

    Give the moves as the proposal lists them.
    """
    if not await round_crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    try:
        await proposal_crud.make_proposed_moves(
            session,
            round_id,
            judge_moves.to_domain(),
        )
    except TabbitProposalOutOfDateError as exc:
        current = Proposal.from_domain(exc.proposal)
        raise RefusalError(ProposalOutOfDate(proposal=current)) from exc

    places = await crud.list_judge_places(session, round_id)
    return [JudgePlace.from_schema(place) for place in places]


@panels_router.post(
    "/debates/{debate_id}/judges/{judge_id}/accepted-conflicts",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("seat")
    | conflict_response(
        "The judge does not have one of the conflicts with the debate",
        ConflictsNotFound,
    ),
)
async def accept_conflicts(
    debate_id: PositiveInt64,
    judge_id: PositiveInt64,
    accepted: AcceptedConflicts,
    session: SessionDep,
) -> None:
    """Accept conflicts that a judge has with speakers or judges in their debate.

    One between two judges is accepted for both of them, whichever of the two it is
    accepted through. One that is already accepted can be accepted again.
    """
    accepting = [conflict.to_domain() for conflict in accepted.conflicts]
    try:
        accepted_id = await crud.accept_conflicts(
            session,
            DebateId(debate_id),
            JudgeId(judge_id),
            accepting,
        )
    except TabbitConflictsNotFoundError as exc:
        raise RefusalError(ConflictsNotFound(judge_ids=[*exc.judge_ids])) from exc
    if accepted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Seat not found.")
