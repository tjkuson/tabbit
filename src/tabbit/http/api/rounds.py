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
from tabbit.database.schemas import round as db_schemas
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitDebateHeldError
from tabbit.exceptions import TabbitLaterRoundDrawnError
from tabbit.exceptions import TabbitOtherDrawError
from tabbit.exceptions import TabbitRoomShortageError
from tabbit.exceptions import TabbitRoomTakenError
from tabbit.exceptions import TabbitRoomUnavailableError
from tabbit.exceptions import TabbitRoundDrawnError
from tabbit.exceptions import TabbitRoundFinishedError
from tabbit.exceptions import TabbitRoundHasBallotsError
from tabbit.exceptions import TabbitRoundSequenceTakenError
from tabbit.exceptions import TabbitRoundUnfinishedError
from tabbit.exceptions import TabbitTeamCountError
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import JudgeAvailability
from tabbit.http.api.schemas.judge import JudgeAvailabilityChange
from tabbit.http.api.schemas.room import RoomAvailability
from tabbit.http.api.schemas.room import RoomAvailabilityChange
from tabbit.http.api.schemas.round import AnnouncedRooms
from tabbit.http.api.schemas.round import DebateRooms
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
        "round has debates, or the tournament does not exist"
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
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "A round with this sequence already exists in this tournament.",
        ) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "A later round already has debates.",
        ) from exc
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
    responses=not_found_response("round") | conflict_response("The round has debates"),
)
async def delete_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a round that has not been drawn."""
    try:
        deleted_id = await crud.delete_round(session, round_id)
    except TabbitRoundDrawnError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "The round already has debates.",
        ) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}",
    responses=not_found_response("round")
    | conflict_response(
        "Round with this sequence already exists, or the round would move and it "
        "or a later round has debates"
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
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "The round already has debates.",
        ) from exc
    except TabbitRoundSequenceTakenError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "A round with this sequence already exists in this tournament.",
        ) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "A later round already has debates.",
        ) from exc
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
        "The round already has debates, an earlier round is unfinished, the number "
        "of available teams is not a multiple of four or is zero, or there are fewer "
        "available rooms than debates"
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
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "The round already has debates.",
        ) from exc
    except TabbitRoundUnfinishedError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "Every earlier round needs a draw and all of its ballots.",
        ) from exc
    except TabbitTeamCountError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            f"Each debate needs 4 teams, so {exc.team_count} teams cannot be drawn.",
        ) from exc
    except TabbitRoomShortageError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            f"Each debate needs a room, so {exc.missing_rooms} more must be available.",
        ) from exc
    if db_debates is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return [Debate.model_validate(db_debate) for db_debate in db_debates]


@rounds_router.delete(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round") | conflict_response("The round has ballots"),
)
async def delete_draw(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete every debate in a round, so that it can be drawn again."""
    try:
        deleted_id = await draw.delete_draw(session, round_id)
    except TabbitRoundHasBallotsError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT, "The round has ballots.") from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}/draw/rooms",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response(
        "One of the debates is not in the draw or has a ballot, the round cannot use "
        "one of the rooms, or two debates would be in the same room"
    ),
)
async def patch_debate_rooms(
    round_id: PositiveInt64,
    debate_rooms: DebateRooms,
    session: SessionDep,
) -> None:
    """Move debates to other rooms, all at the same time."""
    if not await crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    try:
        await room_allocation.move_debates(session, round_id, debate_rooms.room_ids)
    except TabbitOtherDrawError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "One of these debates is not in the draw.",
        ) from exc
    except TabbitDebateHeldError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "One of these debates has a ballot, so it cannot move.",
        ) from exc
    except TabbitRoomUnavailableError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "The round cannot use one of these rooms.",
        ) from exc
    except TabbitRoomTakenError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "Two debates would be in the same room.",
        ) from exc


@rounds_router.put(
    "/{round_id}/draw/announced-rooms",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response("These are not the debates in the draw"),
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
        await draw.set_announced_rooms(session, round_id, announced_rooms.room_names)
    except TabbitOtherDrawError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "These are not the debates in the draw.",
        ) from exc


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
    | conflict_response("The round has debates"),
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
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "The round already has debates.",
        ) from exc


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
        "Every debate in the round has a ballot, or one would be left without a room"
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
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "Every debate in the round already has a ballot.",
        ) from exc
    except TabbitRoomShortageError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            f"Each debate needs a room, so {exc.missing_rooms} more must be available.",
        ) from exc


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
    | conflict_response("Every debate in the round already has a ballot"),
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
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "Every debate in the round already has a ballot.",
        ) from exc
