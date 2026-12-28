import http
from collections.abc import Mapping
from typing import Annotated
from typing import Final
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
from tabbit.debating.debates import DebateId
from tabbit.debating.rooms import TabbitDebateHeldError
from tabbit.debating.rooms import TabbitRoomTakenError
from tabbit.debating.rooms import TabbitRoomUnavailableError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

room_allocation_router: Final = APIRouter(prefix="/tournaments/{slug}")


@final
class MoveDebatesForm(BaseModel):
    """The new room of each debate that moves, by debate ID."""

    model_config = ConfigDict(extra="forbid")

    room_ids: Json[Mapping[PositiveInt64, PositiveInt64]]


@room_allocation_router.get("/debates/{debate_id:int}/room")
async def move_debate_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    session: SessionDep,
) -> Response:
    spare_rooms = await room_allocation.list_spare_rooms(session, debate.round.id)
    swap_ids = await room_allocation.list_swaps(
        session,
        debate.round.id,
        DebateId(debate.id),
    )
    debates = await debate_crud.list_debate_details_in_round(session, debate.round.id)
    return templates.TemplateResponse(
        request=request,
        name="move_debate.html",
        context={
            "tournament": tournament,
            "debate": debate,
            "spare_rooms": spare_rooms,
            "swaps": [other for other in debates if other.id in swap_ids],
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
    new_rooms = {
        DebateId(debate_id): room_id for debate_id, room_id in form.room_ids.items()
    }
    try:
        await room_allocation.move_debates(session, round_.id, new_rooms)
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
