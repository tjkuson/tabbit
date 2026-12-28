import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import room as crud
from tabbit.database.operations.room import TabbitRoomInDrawError
from tabbit.database.operations.room import TabbitRoomNameTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import room as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomInDraw
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import InTournament
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.room import Room
from tabbit.http.api.schemas.room import RoomCreate
from tabbit.http.api.schemas.room import RoomPatch

rooms_router: Final = APIRouter(
    prefix="/rooms",
    tags=[Tags.ROOM],
)


@rooms_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        NameTaken,
        TournamentNotFound,
    ),
)
async def create_room(
    request: Request,
    response: Response,
    room: RoomCreate,
    session: SessionDep,
) -> Room:
    """Create a room, which is used after the tournament's other rooms."""
    room_create = db_schemas.RoomCreate(
        tournament_id=room.tournament_id,
        name=room.name,
    )
    try:
        db_room = await crud.create_room(session, room_create)
    except TabbitRoomNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(request.url_for("get_room", room_id=db_room.id))
    return Room.model_validate(db_room)


@rooms_router.get(
    "/{room_id}",
    responses=not_found_response("room"),
)
async def get_room(
    room_id: PositiveInt64,
    session: SessionDep,
) -> Room:
    db_room = await crud.get_room(session, room_id)
    if db_room is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Room not found.")

    return Room.model_validate(db_room)


@rooms_router.delete(
    "/{room_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("room") | conflict_response(RoomInDraw),
)
async def delete_room(
    room_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await crud.delete_room(session, room_id)
    except TabbitRoomInDrawError as exc:
        raise RefusalError(RoomInDraw()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Room not found.")


@rooms_router.patch(
    "/{room_id}",
    responses=not_found_response("room")
    | conflict_response(
        NameTaken,
    ),
)
async def patch_room(
    room_id: PositiveInt64,
    room_patch: RoomPatch,
    session: SessionDep,
) -> Room:
    db_patch = db_schemas.RoomPatch(**room_patch.model_dump())
    try:
        db_room = await crud.patch_room(session, room_id, db_patch)
    except TabbitRoomNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    if db_room is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Room not found.")

    return Room.model_validate(db_room)


@rooms_router.get("")
async def list_rooms(
    query: Annotated[InTournament, Query()],
    session: SessionDep,
) -> list[Room]:
    """List a tournament's rooms, in the order that rounds use them."""
    db_rooms = await crud.list_rooms(session, query.tournament_id)
    return [Room.model_validate(db_room) for db_room in db_rooms]
