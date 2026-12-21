import http
from typing import Annotated
from typing import Final
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.operations import room as crud
from tabbit.database.operations.room import TabbitRoomInDrawError
from tabbit.database.operations.room import TabbitRoomNameTakenError
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.room import RoomPatch
from tabbit.database.session import SessionDep
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

rooms_router: Final = APIRouter(prefix="/tournaments/{slug}/rooms")


async def _get_room(
    tournament: TournamentDep,
    room_id: PositiveInt64,
    session: SessionDep,
) -> Room:
    room = await crud.get_room(session, room_id)
    if room is None or room.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return room


type RoomDep = Annotated[Room, Depends(_get_room)]


@final
class RoomsForm(BaseModel):
    """The names of the rooms to add, with one on each line."""

    model_config = ConfigDict(extra="forbid")

    names: NonBlankStr


@final
class RoomForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr


@final
class RoomPositionForm(BaseModel):
    """Where a room goes in the list, counting from 1."""

    model_config = ConfigDict(extra="forbid")

    position: PositiveInt64


@rooms_router.get("")
async def rooms_page(
    request: Request,
    tournament: TournamentDep,
    session: SessionDep,
) -> Response:
    """Show every room in a tournament, and the forms to add and move them."""
    rooms = await crud.list_rooms_in_tournament(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="rooms.html",
        context={
            "tournament": tournament,
            "rooms": rooms,
            "names": "",
            "repeated": [],
        },
    )


@rooms_router.post("")
async def add_rooms(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[RoomsForm, Form()],
    session: SessionDep,
) -> Response:
    """Add rooms, unless two would have the same name."""
    lines = [line.strip() for line in form.names.splitlines()]
    names = [line for line in lines if line != ""]
    try:
        await crud.add_rooms(session, tournament.id, names)
    except TabbitRoomNameTakenError as exc:
        rooms = await crud.list_rooms_in_tournament(session, tournament.id)
        return templates.TemplateResponse(
            request=request,
            name="rooms.html",
            context={
                "tournament": tournament,
                "rooms": rooms,
                "names": form.names,
                "repeated": exc.names,
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("rooms_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rooms_router.get("/{room_id:int}")
async def room_page(
    request: Request,
    tournament: TournamentDep,
    room: RoomDep,
    session: SessionDep,
) -> Response:
    """Show the forms to rename a room and delete it."""
    is_used = await crud.is_room_used(session, room.id)
    return templates.TemplateResponse(
        request=request,
        name="room.html",
        context={
            "tournament": tournament,
            "room": room,
            "is_used": is_used,
            "refused": None,
        },
    )


@rooms_router.post("/{room_id:int}")
async def rename_room(
    request: Request,
    tournament: TournamentDep,
    room: RoomDep,
    form: Annotated[RoomForm, Form()],
    session: SessionDep,
) -> Response:
    """Rename a room, unless the new name is taken."""
    try:
        await crud.patch_room(session, room.id, RoomPatch(name=form.name))
    except TabbitRoomNameTakenError:
        is_used = await crud.is_room_used(session, room.id)
        return templates.TemplateResponse(
            request=request,
            name="room.html",
            context={
                "tournament": tournament,
                "room": room,
                "is_used": is_used,
                "refused": form,
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("room_page", slug=tournament.slug, room_id=room.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rooms_router.post("/{room_id:int}/position")
async def move_room(
    request: Request,
    tournament: TournamentDep,
    room: RoomDep,
    form: Annotated[RoomPositionForm, Form()],
    session: SessionDep,
) -> Response:
    """Move a room to a position in the list, or to the end if the list is shorter."""
    rooms = await crud.list_rooms_in_tournament(session, tournament.id)
    order = [other.id for other in rooms if other != room]
    order.insert(form.position - 1, room.id)
    await crud.order_rooms(session, tournament.id, order)
    return RedirectResponse(
        request.url_for("rooms_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rooms_router.post("/{room_id:int}/delete")
async def remove_room(
    request: Request,
    tournament: TournamentDep,
    room: RoomDep,
    session: SessionDep,
) -> Response:
    """Delete a room that no debate is in."""
    try:
        await crud.delete_room(session, room.id)
    except TabbitRoomInDrawError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("rooms_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
