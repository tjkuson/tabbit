import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import Body
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response
from pydantic import MISSING
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import availability as availability_crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import draw
from tabbit.database.operations import judge_availability
from tabbit.database.operations import room_allocation
from tabbit.database.operations import round as crud
from tabbit.database.operations import team_availability
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.draw import TabbitBreaksOutOfDateError
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.draw import TabbitRoundHasResultsError
from tabbit.database.operations.edit_draw import edit_draw
from tabbit.database.operations.room import TabbitRoomsNotFoundError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import TabbitRoundInDrawnBreakError
from tabbit.database.operations.round import TabbitRoundMissedByTeamError
from tabbit.database.operations.round import TabbitRoundSequenceTakenError
from tabbit.database.operations.team import TabbitTeamsNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import round as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.elimination import TabbitBreakRoundNotReadyError
from tabbit.debating.elimination import TabbitRoundWithoutCategoryError
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.format_rules import TabbitNoPreparedRoundsError
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panel_sizes import TabbitEvenPanelError
from tabbit.debating.positions import TabbitPositionsNotInFormatError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.rooms import TabbitDebateHeldError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rooms import TabbitRoomTakenError
from tabbit.debating.rooms import TabbitRoomUnavailableError
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
from tabbit.debating.rounds import TabbitEliminationRoundError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.rounds import TabbitRoundFinishedError
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.teams import TabbitTeamInMultipleDebatesError
from tabbit.debating.teams import TabbitTeamsUnseededError
from tabbit.debating.turnout import TabbitTeamCountError
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BreakRoundNotReady
from tabbit.http.api.problems import BreaksOutOfDate
from tabbit.http.api.problems import DebateChanged
from tabbit.http.api.problems import DebateHasFeedback
from tabbit.http.api.problems import DebateHeld
from tabbit.http.api.problems import DebatesNotInDraw
from tabbit.http.api.problems import DrawnInAdvance
from tabbit.http.api.problems import EarlierRoundUnfinished
from tabbit.http.api.problems import EliminationRound
from tabbit.http.api.problems import EvenPanel
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import NoPreparedRounds
from tabbit.http.api.problems import PositionsNotInFormat
from tabbit.http.api.problems import PreliminaryRoundUnfinished
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomShortage
from tabbit.http.api.problems import RoomsNotFound
from tabbit.http.api.problems import RoomTaken
from tabbit.http.api.problems import RoomUnavailable
from tabbit.http.api.problems import RoundDrawn
from tabbit.http.api.problems import RoundFinished
from tabbit.http.api.problems import RoundHasJudges
from tabbit.http.api.problems import RoundHasResults
from tabbit.http.api.problems import RoundInDrawnBreak
from tabbit.http.api.problems import RoundMissedByTeam
from tabbit.http.api.problems import RoundWithoutBreakCategory
from tabbit.http.api.problems import SequenceTaken
from tabbit.http.api.problems import TeamInMultipleDebates
from tabbit.http.api.problems import TeamsDoNotFillDebates
from tabbit.http.api.problems import TeamsNotFound
from tabbit.http.api.problems import TeamsUnseeded
from tabbit.http.api.problems import TeamWithdrew
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.availability import JudgeAvailability
from tabbit.http.api.schemas.availability import RoomAvailability
from tabbit.http.api.schemas.availability import RoundAvailability
from tabbit.http.api.schemas.availability import RoundAvailabilityPatch
from tabbit.http.api.schemas.availability import TeamAvailability
from tabbit.http.api.schemas.breaks import NotReadyCategory
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.debate import debate_from_details
from tabbit.http.api.schemas.fields import InTournament
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.round import DebateMoves
from tabbit.http.api.schemas.round import DrawCreate
from tabbit.http.api.schemas.round import DrawEdit
from tabbit.http.api.schemas.round import Round
from tabbit.http.api.schemas.round import RoundCreate
from tabbit.http.api.schemas.round import RoundPatch
from tabbit.sentinel import Unset

rounds_router: Final = APIRouter(
    prefix="/rounds",
    tags=[Tags.ROUND],
)


@rounds_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        SequenceTaken,
        LaterRoundDrawn,
        DrawnInAdvance,
        TournamentNotFound,
        NoPreparedRounds,
        EvenPanel,
    ),
)
async def create_round(
    request: Request,
    response: Response,
    round_: RoundCreate,
    session: SessionDep,
) -> Round:
    """Create a round, with the same availability as the one before."""
    round_create = db_schemas.RoundCreate(
        tournament_id=round_.tournament_id,
        sequence=round_.sequence,
        name=round_.name,
        abbreviation=round_.abbreviation,
        kind=round_.kind,
        adjudication=round_.adjudication,
        preparation_choice=round_.preparation_choice,
        smallest_panel=(
            Unset if round_.smallest_panel is MISSING else round_.smallest_panel
        ),
    )
    try:
        db_round = await crud.create_round(session, round_create)
    except TabbitRoundSequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    except TabbitDrawnInAdvanceError as exc:
        raise RefusalError(DrawnInAdvance()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    except TabbitNoPreparedRoundsError as exc:
        raise RefusalError(NoPreparedRounds()) from exc
    except TabbitEvenPanelError as exc:
        raise RefusalError(EvenPanel()) from exc
    response.headers["Location"] = str(
        request.url_for("get_round", round_id=db_round.id)
    )
    return Round.model_validate(db_round)


@rounds_router.get(
    "/{round_id}",
    responses=not_found_response("round"),
)
async def get_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> Round:
    db_round = await crud.get_round(session, round_id)
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return Round.model_validate(db_round)


@rounds_router.delete(
    "/{round_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round")
    | conflict_response(
        RoundDrawn,
        RoundInDrawnBreak,
        RoundMissedByTeam,
    ),
)
async def delete_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await crud.delete_round(session, round_id)
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundInDrawnBreakError as exc:
        raise RefusalError(RoundInDrawnBreak()) from exc
    except TabbitRoundMissedByTeamError as exc:
        raise RefusalError(RoundMissedByTeam()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}",
    responses=not_found_response("round")
    | conflict_response(
        RoundDrawn,
        SequenceTaken,
        LaterRoundDrawn,
        RoundMissedByTeam,
        NoPreparedRounds,
        EvenPanel,
    ),
)
async def patch_round(
    round_id: PositiveInt64,
    round_patch: RoundPatch,
    session: SessionDep,
) -> Round:
    """A round cannot move once it has debates, or to before a round that has them."""
    patch_data = round_patch.model_dump()
    db_patch = db_schemas.RoundPatch(**patch_data)
    try:
        db_round = await crud.patch_round(session, round_id, db_patch)
    except TabbitNoPreparedRoundsError as exc:
        raise RefusalError(NoPreparedRounds()) from exc
    except TabbitEvenPanelError as exc:
        raise RefusalError(EvenPanel()) from exc
    except TabbitRoundMissedByTeamError as exc:
        raise RefusalError(RoundMissedByTeam()) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundSequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return Round.model_validate(db_round)


@rounds_router.get("")
async def list_rounds(
    query: Annotated[InTournament, Query()],
    session: SessionDep,
) -> list[Round]:
    """List a tournament's rounds, in the order that they are held."""
    db_rounds = await crud.list_rounds(session, query.tournament_id)
    return [Round.model_validate(db_round) for db_round in db_rounds]


@rounds_router.post(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.CREATED,
    responses=not_found_response("round")
    | conflict_response(
        RoundDrawn,
        DrawnInAdvance,
        EarlierRoundUnfinished,
        PreliminaryRoundUnfinished,
        RoundWithoutBreakCategory,
        BreakRoundNotReady,
        TeamInMultipleDebates,
        BreaksOutOfDate,
        TeamsDoNotFillDebates,
        TeamsUnseeded,
        RoomShortage,
    ),
)
async def create_draw(
    round_id: PositiveInt64,
    draw_create: Annotated[DrawCreate, Body(default_factory=DrawCreate)],
    session: SessionDep,
) -> list[Debate]:
    """Draw a round's debates.

    A preliminary round has every available team, drawn using earlier results. If the
    tournament draws all of those in advance, they cannot be drawn on their own. An
    elimination round has the teams of each of its break categories. Their positions
    are drawn by lot in British Parliamentary. In the other formats, the teams toss
    for sides after the draw.
    """
    try:
        db_debates = await draw.create_draw(
            session,
            round_id,
            kept_breaks={
                kept.break_category_id: kept.team_ids
                for kept in draw_create.kept_breaks
            },
        )
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitDrawnInAdvanceError as exc:
        raise RefusalError(DrawnInAdvance()) from exc
    except TabbitRoundUnfinishedError as exc:
        raise RefusalError(EarlierRoundUnfinished()) from exc
    except TabbitPreliminaryRoundUnfinishedError as exc:
        raise RefusalError(PreliminaryRoundUnfinished()) from exc
    except TabbitRoundWithoutCategoryError as exc:
        raise RefusalError(RoundWithoutBreakCategory()) from exc
    except TabbitBreakRoundNotReadyError as exc:
        not_ready = [
            NotReadyCategory(break_category_id=category_id, reason=reason)
            for category_id, reason in exc.not_ready.items()
        ]
        raise RefusalError(BreakRoundNotReady(not_ready=not_ready)) from exc
    except TabbitTeamInMultipleDebatesError as exc:
        refusal = TeamInMultipleDebates(team_ids=sorted(exc.team_ids))
        raise RefusalError(refusal) from exc
    except TabbitBreaksOutOfDateError as exc:
        refusal = BreaksOutOfDate(break_category_ids=exc.category_ids)
        raise RefusalError(refusal) from exc
    except TabbitTeamCountError as exc:
        refusal = TeamsDoNotFillDebates(
            team_count=exc.team_count,
            teams_per_debate=exc.teams_per_debate,
        )
        raise RefusalError(refusal) from exc
    except TabbitTeamsUnseededError as exc:
        raise RefusalError(TeamsUnseeded(team_ids=sorted(exc.team_ids))) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    if db_debates is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return [debate_from_details(db_debate) for db_debate in db_debates]


@rounds_router.delete(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response(
        RoundHasResults,
        RoundHasJudges,
        DrawnInAdvance,
        LaterRoundDrawn,
    ),
)
async def delete_draw(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a round's debates.

    If the tournament draws every preliminary round at once, their draw can only be
    deleted as a whole.
    """
    try:
        deleted_id = await draw.delete_draw(session, round_id)
    except TabbitRoundHasResultsError as exc:
        raise RefusalError(RoundHasResults()) from exc
    except TabbitRoundHasJudgesError as exc:
        raise RefusalError(RoundHasJudges()) from exc
    except TabbitDrawnInAdvanceError as exc:
        raise RefusalError(DrawnInAdvance()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")


@rounds_router.patch(
    "/{round_id}/draw/rooms",
    responses=not_found_response("draw")
    | conflict_response(
        DebatesNotInDraw,
        DebateHeld,
        RoomUnavailable,
        RoomTaken,
    ),
)
async def patch_debate_rooms(
    round_id: PositiveInt64,
    debate_moves: DebateMoves,
    session: SessionDep,
) -> list[Debate]:
    """Move debates to other rooms, all at the same time."""
    if not await crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    try:
        await room_allocation.move_debates(session, round_id, debate_moves.to_domain())
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc
    except TabbitDebateHeldError as exc:
        raise RefusalError(DebateHeld()) from exc
    except TabbitRoomUnavailableError as exc:
        raise RefusalError(RoomUnavailable()) from exc
    except TabbitRoomTakenError as exc:
        raise RefusalError(RoomTaken()) from exc

    db_debates = await debate_crud.list_debates_in_rounds(session, [round_id])
    return [debate_from_details(db_debate) for db_debate in db_debates]


@rounds_router.patch(
    "/{round_id}/draw/teams",
    responses=not_found_response("draw")
    | conflict_response(
        EliminationRound,
        DebatesNotInDraw,
        DebateChanged,
        TeamsNotFound,
        PositionsNotInFormat,
        DebateHeld,
        DebateHasFeedback,
        TeamWithdrew,
        TeamInMultipleDebates,
        LaterRoundDrawn,
        RoomShortage,
    ),
)
async def patch_debate_teams(
    round_id: PositiveInt64,
    draw_edit: DrawEdit,
    session: SessionDep,
) -> list[Debate]:
    """Edit the teams in a preliminary round's debates, all at the same time.

    This is for when it is too late to draw the round again, such as when a swing team
    takes the place of one that has not come. A debate that has a result or feedback
    keeps its teams, but the positions that they were in can be put right.
    """
    if not await crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    edits = draw_edit.to_domain()
    try:
        await edit_draw(session, round_id, edits)
    except TabbitEliminationRoundError as exc:
        raise RefusalError(EliminationRound()) from exc
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc
    except TabbitDebateChangedError as exc:
        raise RefusalError(DebateChanged()) from exc
    except TabbitTeamsNotFoundError as exc:
        raise RefusalError(TeamsNotFound(team_ids=sorted(exc.team_ids))) from exc
    except TabbitPositionsNotInFormatError as exc:
        raise RefusalError(PositionsNotInFormat()) from exc
    except TabbitDebateHeldError as exc:
        raise RefusalError(DebateHeld()) from exc
    except TabbitDebateHasFeedbackError as exc:
        raise RefusalError(DebateHasFeedback()) from exc
    except TabbitTeamWithdrewError as exc:
        raise RefusalError(TeamWithdrew()) from exc
    except TabbitTeamInMultipleDebatesError as exc:
        refusal = TeamInMultipleDebates(team_ids=sorted(exc.team_ids))
        raise RefusalError(refusal) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc

    db_debates = await debate_crud.list_debates_in_rounds(session, [round_id])
    return [debate_from_details(db_debate) for db_debate in db_debates]


@rounds_router.get(
    "/{round_id}/availability",
    responses=not_found_response("round"),
)
async def get_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> RoundAvailability:
    """Say which teams, judges, and rooms a round can use."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return await _describe_availability(session, round_id)


@rounds_router.patch(
    "/{round_id}/availability",
    responses=not_found_response("round")
    | conflict_response(
        TeamsNotFound,
        JudgesNotFound,
        RoomsNotFound,
        EliminationRound,
        RoundDrawn,
        RoundFinished,
        RoomShortage,
    ),
)
async def patch_availability(
    round_id: PositiveInt64,
    availability_patch: RoundAvailabilityPatch,
    session: SessionDep,
) -> RoundAvailability:
    """Change which teams, judges, and rooms a round can use, all at the same time."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    changes = availability_patch.to_schema()
    try:
        await availability_crud.change_availability(session, round_id, changes)
    except TabbitTeamsNotFoundError as exc:
        raise RefusalError(TeamsNotFound(team_ids=sorted(exc.team_ids))) from exc
    except TabbitJudgesNotFoundError as exc:
        raise RefusalError(JudgesNotFound(judge_ids=sorted(exc.judge_ids))) from exc
    except TabbitRoomsNotFoundError as exc:
        raise RefusalError(RoomsNotFound(room_ids=sorted(exc.room_ids))) from exc
    except TabbitEliminationRoundError as exc:
        raise RefusalError(EliminationRound()) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundFinishedError as exc:
        raise RefusalError(RoundFinished()) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    return await _describe_availability(session, round_id)


async def _describe_availability(
    session: AsyncSession,
    round_id: int,
) -> RoundAvailability:
    teams = await team_availability.list_team_availability(session, round_id)
    judges = await judge_availability.list_judge_availability(session, round_id)
    rooms = await room_allocation.list_room_availability(session, round_id)
    return RoundAvailability(
        teams=[TeamAvailability.from_schema(entry) for entry in teams],
        judges=[JudgeAvailability.from_schema(entry) for entry in judges],
        rooms=[RoomAvailability.from_schema(entry) for entry in rooms],
    )
