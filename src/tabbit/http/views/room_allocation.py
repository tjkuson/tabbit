import enum
import http
from collections.abc import Mapping
from typing import Annotated
from typing import Final
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Json

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import room_allocation
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitDebateHeldError
from tabbit.exceptions import TabbitOtherDrawError
from tabbit.exceptions import TabbitRoomShortageError
from tabbit.exceptions import TabbitRoomTakenError
from tabbit.exceptions import TabbitRoomUnavailableError
from tabbit.exceptions import TabbitRoundFinishedError
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

room_allocation_router: Final = APIRouter(prefix="/tournaments/{slug}")


@final
class Ticks(enum.StrEnum):
    """Which rooms start out ticked."""

    SAVED = "saved"
    ALL = "all"
    NONE = "none"


@final
class Rounds(enum.StrEnum):
    """Which rounds to change the rooms of."""

    THIS = "this"
    THIS_AND_LATER = "this_and_later"


@final
class RoomAvailabilityForm(BaseModel):
    """The rooms that are ticked, and those available when the page was opened."""

    model_config = ConfigDict(extra="forbid")

    available_before: list[PositiveInt64] = []
    available: list[PositiveInt64] = []
    rounds: Rounds


@final
class MoveDebatesForm(BaseModel):
    """The new room of each debate that moves, by debate ID."""

    model_config = ConfigDict(extra="forbid")

    room_ids: Json[Mapping[PositiveInt64, PositiveInt64]]


@room_allocation_router.get("/rounds/{round_id:int}/rooms")
async def room_availability_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
    tick: Ticks = Ticks.SAVED,
) -> Response:
    """Show which rooms a round can use. Ticking rooms saves nothing by itself."""
    rooms = await room_allocation.list_room_availability(session, round_.id)
    match tick:
        case Ticks.SAVED:
            ticked = [entry.room.id for entry in rooms if entry.is_available]
        case Ticks.ALL:
            ticked = [entry.room.id for entry in rooms]
        case Ticks.NONE:
            ticked = []
        case _:  # pragma: no cover
            assert_never(tick)

    return templates.TemplateResponse(
        request=request,
        name="room_availability.html",
        context={
            "tournament": tournament,
            "round": round_,
            "rooms": rooms,
            "ticked": ticked,
            "missing_rooms": 0,
        },
    )


@room_allocation_router.post("/rounds/{round_id:int}/rooms")
async def save_room_availability(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    rounds: RoundsDep,
    form: Annotated[RoomAvailabilityForm, Form()],
    session: SessionDep,
) -> Response:
    """Save only what the user changed, so that an old page undoes nothing else."""
    match form.rounds:
        case Rounds.THIS:
            round_ids = [round_.id]
        case Rounds.THIS_AND_LATER:
            round_ids = [
                other.id for other in rounds if other.sequence >= round_.sequence
            ]
        case _:  # pragma: no cover
            assert_never(form.rounds)

    added = set(form.available) - set(form.available_before)
    removed = set(form.available_before) - set(form.available)
    changes = dict.fromkeys(added, True) | dict.fromkeys(removed, False)
    try:
        await room_allocation.change_room_availability(session, round_ids, changes)
    except TabbitRoundFinishedError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitRoomShortageError as exc:
        rooms = await room_allocation.list_room_availability(session, round_.id)
        return templates.TemplateResponse(
            request=request,
            name="room_availability.html",
            context={
                "tournament": tournament,
                "round": round_,
                "rooms": rooms,
                "ticked": [
                    entry.room.id
                    for entry in rooms
                    if changes.get(entry.room.id, entry.is_available)
                ],
                "missing_rooms": exc.missing_rooms,
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@room_allocation_router.get("/debates/{debate_id:int}/room")
async def move_debate_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    session: SessionDep,
) -> Response:
    """Show the rooms that a debate can move to, and the debates it can swap with."""
    spare_rooms = await room_allocation.list_spare_rooms(session, debate.round.id)
    debates = await debate_crud.list_debate_details_in_round(session, debate.round.id)
    return templates.TemplateResponse(
        request=request,
        name="move_debate.html",
        context={
            "tournament": tournament,
            "debate": debate,
            "spare_rooms": spare_rooms,
            "swaps": [
                other
                for other in debates
                if other.id != debate.id and not other.has_ballot
            ],
        },
    )


@room_allocation_router.post("/rounds/{round_id:int}/draw/rooms")
async def move_debates(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[MoveDebatesForm, Form()],
    session: SessionDep,
) -> Response:
    """Move debates to the rooms that the page showed, or none if one cannot."""
    try:
        await room_allocation.move_debates(session, round_.id, form.room_ids)
    except (
        TabbitOtherDrawError,
        TabbitDebateHeldError,
        TabbitRoomUnavailableError,
        TabbitRoomTakenError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
