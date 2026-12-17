import http
import logging
from collections.abc import Mapping
from dataclasses import dataclass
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
from tabbit.database.operations import draw
from tabbit.database.operations import judge_availability
from tabbit.database.operations import motion as motion_crud
from tabbit.database.operations import room_allocation
from tabbit.database.operations import round as crud
from tabbit.database.operations import team_availability
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import Turnout
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.exceptions import TabbitLaterRoundDrawnError
from tabbit.exceptions import TabbitOtherDrawError
from tabbit.exceptions import TabbitRoomShortageError
from tabbit.exceptions import TabbitRoundDrawnError
from tabbit.exceptions import TabbitRoundHasBallotsError
from tabbit.exceptions import TabbitRoundSequenceTakenError
from tabbit.exceptions import TabbitRoundUnfinishedError
from tabbit.exceptions import TabbitTeamCountError
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import CurrentRoundDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)

rounds_router: Final = APIRouter(prefix="/tournaments/{slug}/rounds")


@final
@dataclass(frozen=True, slots=True)
class DrawnTeam:
    """Where a team has to go, and the position that it debates in."""

    name: str
    room: Room
    position: DebatePosition


@final
class RoundForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: PositiveInt64


@final
class AnnouncedRoomsForm(BaseModel):
    """The name of the room that the page showed for each debate, by debate ID."""

    model_config = ConfigDict(extra="forbid")

    room_names: Json[Mapping[PositiveInt64, NonBlankStr]]


@final
class DeleteDrawForm(BaseModel):
    """The debates in the draw that the user chose to delete."""

    model_config = ConfigDict(extra="forbid")

    debate_ids: list[PositiveInt64]


@rounds_router.post("")
async def add_round(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[RoundForm, Form()],
    session: SessionDep,
) -> Response:
    """Add a round. Sending the form twice adds only one."""
    round_ = RoundCreate(
        tournament_id=tournament.id,
        sequence=form.sequence,
        name=f"Round {form.sequence}",
        abbreviation=None,
    )
    try:
        await crud.create_round(session, round_)
    except TabbitRoundSequenceTakenError:
        logger.info(
            "Round already exists.",
            extra={"tournament_id": tournament.id, "sequence": form.sequence},
        )
    except TabbitLaterRoundDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tournament_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.get("/{round_id:int}")
async def round_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    current: CurrentRoundDep,
    session: SessionDep,
) -> Response:
    """Show a round's debates and ballots, or what it needs before it is drawn."""
    teams = await team_availability.list_team_availability(session, round_.id)
    motion_count = await motion_crud.count_motions(session, round_.id)
    rooms = await room_allocation.list_room_availability(session, round_.id)
    judges = await judge_availability.list_judge_availability(session, round_.id)
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    missing = []
    entered = []
    for details in debates:
        debate = details.debate
        match debate:
            case DecidedDebate():
                entered.append(details)
            case UndecidedDebate():
                missing.append(details)
            case _:  # pragma: no cover
                assert_never(debate)

    return templates.TemplateResponse(
        request=request,
        name="round.html",
        context={
            "tournament": tournament,
            "round": round_,
            "current": current,
            "turnout": Turnout(sum(team.is_available for team in teams)),
            "motion_count": motion_count,
            "available_room_count": sum(room.is_available for room in rooms),
            "available_judge_count": sum(judge.is_available for judge in judges),
            "positions": list(DebatePosition),
            "missing": missing,
            "entered": entered,
            "room_names": {details.id: details.room.name for details in debates},
            "moved": [details for details in debates if details.has_moved],
        },
    )


@rounds_router.post("/{round_id:int}/draw")
async def draw_round(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
) -> Response:
    """Draw a round, then show its debates. Drawing it twice keeps the first draw."""
    try:
        await draw.create_draw(session, round_.id)
    except TabbitRoundDrawnError:
        logger.info("Round is already drawn.", extra={"round_id": round_.id})
    except (
        TabbitRoundUnfinishedError,
        TabbitTeamCountError,
        TabbitRoomShortageError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.get("/{round_id:int}/draw")
async def draw_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
) -> Response:
    """Show where every debate and team is, to project or print."""
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if len(debates) == 0:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return templates.TemplateResponse(
        request=request,
        name="draw.html",
        context={
            "tournament": tournament,
            "round": round_,
            "positions": list(DebatePosition),
            "debates": debates,
            "teams": [
                DrawnTeam(name=team.name, room=details.room, position=position)
                for details in debates
                for position, team in details.teams.items()
            ],
        },
    )


@rounds_router.post("/{round_id:int}/draw/announced-rooms")
async def set_announced_rooms(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[AnnouncedRoomsForm, Form()],
    session: SessionDep,
) -> Response:
    """Record that the rooms that the page showed have been announced."""
    try:
        await draw.set_announced_rooms(session, round_.id, form.room_names)
    except TabbitOtherDrawError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/draw/delete")
async def remove_draw(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[DeleteDrawForm, Form()],
    session: SessionDep,
) -> Response:
    """Delete a round's draw, unless it has ballots or has been drawn again."""
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if set(form.debate_ids) != {debate.id for debate in debates}:
        raise HTTPException(http.HTTPStatus.CONFLICT)

    try:
        await draw.delete_draw(session, round_.id)
    except TabbitRoundHasBallotsError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/delete")
async def remove_round(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
) -> Response:
    """Delete a round that has not been drawn."""
    try:
        await crud.delete_round(session, round_.id)
    except TabbitRoundDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tournament_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
