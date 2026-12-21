import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import draw
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import judge_availability
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import room_allocation
from tabbit.database.operations import round as crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import team_availability
from tabbit.database.operations.draw import TabbitRoundHasBallotsError
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import TabbitRoundSequenceTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import round as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import TabbitRoundUnfinishedError
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError
from tabbit.debating.rooms import TabbitDebateHeldError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rooms import TabbitRoomTakenError
from tabbit.debating.rooms import TabbitRoomUnavailableError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.rounds import TabbitRoundFinishedError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import DebateHeld
from tabbit.http.api.problems import DebatesNotInDraw
from tabbit.http.api.problems import EarlierRoundUnfinished
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomShortage
from tabbit.http.api.problems import RoomTaken
from tabbit.http.api.problems import RoomUnavailable
from tabbit.http.api.problems import RoundDrawn
from tabbit.http.api.problems import RoundFinished
from tabbit.http.api.problems import RoundHasBallots
from tabbit.http.api.problems import RoundHasJudges
from tabbit.http.api.problems import SequenceTaken
from tabbit.http.api.problems import TeamsDoNotFillDebates
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import JudgeAvailability
from tabbit.http.api.schemas.judge import JudgeAvailabilityChange
from tabbit.http.api.schemas.room import RoomAvailability
from tabbit.http.api.schemas.room import RoomAvailabilityChange
from tabbit.http.api.schemas.round import AnnouncedRooms
from tabbit.http.api.schemas.round import DebateMoves
from tabbit.http.api.schemas.round import ListRoundsQuery
from tabbit.http.api.schemas.round import Round
from tabbit.http.api.schemas.round import RoundCreate
from tabbit.http.api.schemas.round import RoundPatch
from tabbit.http.api.schemas.team import TeamAvailability
from tabbit.http.api.schemas.team import TeamAvailabilityChange

rounds_router: Final = APIRouter(
    prefix="/rounds",
    tags=[Tags.ROUND],
)


@rounds_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        "A round with this sequence already exists in this tournament, a later "
        "round has debates, or the tournament does not exist",
        SequenceTaken,
        LaterRoundDrawn,
        TournamentNotFound,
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
    )
    try:
        db_round = await crud.create_round(session, round_create)
    except TabbitRoundSequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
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
    """Get a round using its ID."""
    db_round = await crud.get_round(session, round_id)
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return Round.model_validate(db_round)


@rounds_router.delete(
    "/{round_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round")
    | conflict_response("The round has debates", RoundDrawn),
)
async def delete_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a round that has not been drawn."""
    try:
        deleted_id = await crud.delete_round(session, round_id)
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}",
    responses=not_found_response("round")
    | conflict_response(
        "Round with this sequence already exists, or the round would move and it "
        "or a later round has debates",
        RoundDrawn,
        SequenceTaken,
        LaterRoundDrawn,
    ),
)
async def patch_round(
    round_id: PositiveInt64,
    round_patch: RoundPatch,
    session: SessionDep,
) -> Round:
    """Patch an existing round. A round keeps its place once it is drawn."""
    patch_data = round_patch.model_dump()
    db_patch = db_schemas.RoundPatch(**patch_data)
    try:
        db_round = await crud.patch_round(session, round_id, db_patch)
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
    query: Annotated[ListRoundsQuery, Query()],
    session: SessionDep,
) -> list[Round]:
    """List rounds with optional filtering and pagination."""
    db_query = db_schemas.ListRoundsQuery(**query.model_dump())
    db_rounds = await crud.list_rounds(session, db_query)
    return [Round.model_validate(db_round) for db_round in db_rounds]


@rounds_router.post(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.CREATED,
    responses=not_found_response("round")
    | conflict_response(
        "The round already has debates, an earlier round is unfinished, the "
        "available teams do not fill a whole number of debates, or there are fewer "
        "available rooms than debates",
        RoundDrawn,
        EarlierRoundUnfinished,
        TeamsDoNotFillDebates,
        RoomShortage,
    ),
)
async def create_draw(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[Debate]:
    """Draw every available team into debates, using earlier results."""
    try:
        db_debates = await draw.create_draw(session, round_id)
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundUnfinishedError as exc:
        raise RefusalError(EarlierRoundUnfinished()) from exc
    except TabbitTeamCountError as exc:
        refusal = TeamsDoNotFillDebates(
            team_count=exc.team_count,
            teams_per_debate=exc.teams_per_debate,
        )
        raise RefusalError(refusal) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    if db_debates is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return [Debate.model_validate(db_debate) for db_debate in db_debates]


@rounds_router.delete(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round")
    | conflict_response(
        "The round has ballots, or judges on its debates",
        RoundHasBallots,
        RoundHasJudges,
    ),
)
async def delete_draw(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete every debate in a round, so that it can be drawn again.

    Take the judges off its debates first, so that no panel is lost by mistake.
    """
    try:
        deleted_id = await draw.delete_draw(session, round_id)
    except TabbitRoundHasBallotsError as exc:
        raise RefusalError(RoundHasBallots()) from exc
    except TabbitRoundHasJudgesError as exc:
        raise RefusalError(RoundHasJudges()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}/draw/rooms",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response(
        "One of the debates is not in the draw or has a ballot, the round cannot use "
        "one of the rooms, or two debates would be in the same room",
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
) -> None:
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


@rounds_router.put(
    "/{round_id}/draw/announced-rooms",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response("These are not the debates in the draw", DebatesNotInDraw),
)
async def put_announced_rooms(
    round_id: PositiveInt64,
    announced_rooms: AnnouncedRooms,
    session: SessionDep,
) -> None:
    """Record the room that has been announced for each debate in the draw."""
    if not await crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    try:
        await draw.set_announced_rooms(session, round_id, announced_rooms.to_domain())
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc


@rounds_router.get(
    "/{round_id}/teams",
    responses=not_found_response("round"),
)
async def list_team_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[TeamAvailability]:
    """List the tournament's teams, and whether each one can debate in the round.

    If the round has debates, only the teams in them are available.
    """
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    availability = await team_availability.list_team_availability(session, round_id)
    return [
        TeamAvailability(team_id=entry.team.id, is_available=entry.is_available)
        for entry in availability
    ]


@rounds_router.put(
    "/{round_id}/teams/{team_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round or team")
    | conflict_response("The round has debates", RoundDrawn),
)
async def put_team_availability(
    round_id: PositiveInt64,
    team_id: PositiveInt64,
    change: TeamAvailabilityChange,
    session: SessionDep,
) -> None:
    """Make a team available or unavailable for a round, but no other.

    The team keeps its points from the rounds that it was in.
    """
    round_ = await crud.get_round(session, round_id)
    if round_ is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")
    team = await team_crud.get_team(session, team_id)
    if team is None or team.tournament_id != round_.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    try:
        await team_availability.change_team_availability(
            session,
            [round_id],
            {team_id: change.is_available},
        )
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc


@rounds_router.get(
    "/{round_id}/rooms",
    responses=not_found_response("round"),
)
async def list_room_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[RoomAvailability]:
    """List the tournament's rooms, and whether the round can use each one."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    availability = await room_allocation.list_room_availability(session, round_id)
    return [
        RoomAvailability(room_id=entry.room.id, is_available=entry.is_available)
        for entry in availability
    ]


@rounds_router.put(
    "/{round_id}/rooms/{room_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round or room")
    | conflict_response(
        "Every debate in the round has a ballot, or one would be left without a room",
        RoundFinished,
        RoomShortage,
    ),
)
async def put_room_availability(
    round_id: PositiveInt64,
    room_id: PositiveInt64,
    change: RoomAvailabilityChange,
    session: SessionDep,
) -> None:
    """Make a room available or unavailable for a round.

    If the round is drawn, a debate that has no ballot leaves a room that is no
    longer available.
    """
    round_ = await crud.get_round(session, round_id)
    if round_ is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")
    room = await room_crud.get_room(session, room_id)
    if room is None or room.tournament_id != round_.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Room not found.")

    try:
        await room_allocation.change_room_availability(
            session,
            [round_id],
            {room_id: change.is_available},
        )
    except TabbitRoundFinishedError as exc:
        raise RefusalError(RoundFinished()) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc


@rounds_router.get(
    "/{round_id}/judges",
    responses=not_found_response("round"),
)
async def list_judge_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[JudgeAvailability]:
    """List the tournament's judges, and whether each one can judge in the round."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    availability = await judge_availability.list_judge_availability(session, round_id)
    return [
        JudgeAvailability(judge_id=entry.judge.id, is_available=entry.is_available)
        for entry in availability
    ]


@rounds_router.put(
    "/{round_id}/judges/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round or judge")
    | conflict_response(
        "Every debate in the round already has a ballot",
        RoundFinished,
    ),
)
async def put_judge_availability(
    round_id: PositiveInt64,
    judge_id: PositiveInt64,
    change: JudgeAvailabilityChange,
    session: SessionDep,
) -> None:
    """Make a judge available or unavailable for a round."""
    round_ = await crud.get_round(session, round_id)
    if round_ is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")
    judge = await judge_crud.get_judge(session, judge_id)
    if judge is None or judge.tournament_id != round_.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    try:
        await judge_availability.change_judge_availability(
            session,
            [round_id],
            {judge_id: change.is_available},
        )
    except TabbitRoundFinishedError as exc:
        raise RefusalError(RoundFinished()) from exc
