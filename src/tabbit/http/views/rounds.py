import http
import logging
from collections.abc import Mapping
from collections.abc import Sequence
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
from tabbit.database.operations import motion as motion_crud
from tabbit.database.operations import panel as panel_crud
from tabbit.database.operations import round as crud
from tabbit.database.operations.availability import count_available
from tabbit.database.operations.draw import TabbitRoundHasBallotsError
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import TabbitRoundSequenceTakenError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import JudgePlace
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.session import SessionDep
from tabbit.debating import panels
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import TabbitRoundUnfinishedError
from tabbit.debating.british_parliamentary import Turnout
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import DebateId
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import CurrentRoundDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import ShownSeat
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
@dataclass(frozen=True, slots=True)
class DrawnJudge:
    """Where a judge has to go, and what they do there."""

    name: str
    room: Room
    role: JudgeRole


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
    counts = await count_available(session, tournament.id)
    available = counts[round_.id]
    motion_count = await motion_crud.count_motions(session, round_.id)
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    seats = await panel_crud.list_seats(session, round_.id)
    without_chair = await panel_crud.count_debates_without_chair(session, round_.id)
    absent_judges = await panel_crud.count_absent_judges(session, round_.id)
    with_unaccepted = await panel_crud.count_debates_with_unaccepted_conflicts(
        session,
        round_.id,
    )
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
            "turnout": Turnout(available.teams),
            "motion_count": motion_count,
            "available": available,
            "positions": list(DebatePosition),
            "missing": missing,
            "entered": entered,
            "room_names": {details.id: details.room.name for details in debates},
            "moved": [details for details in debates if details.has_moved],
            "debates_without_chair": without_chair,
            "absent_judges": absent_judges,
            "debates_with_unaccepted_conflicts": with_unaccepted,
            "seats": [
                ShownSeat(judge_id=judge_id, debate_id=seat.debate_id, role=seat.role)
                for judge_id, seat in seats.items()
            ],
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

    places = await panel_crud.list_judge_places(session, round_.id)
    panel_of = {details.id: _list_drawn_judges(details, places) for details in debates}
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
            "panel_of": panel_of,
            "judges": [judge for panel in panel_of.values() for judge in panel],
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
    """Delete a round's draw, unless it has ballots, judges, or a newer draw."""
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if set(form.debate_ids) != {debate.id for debate in debates}:
        raise HTTPException(http.HTTPStatus.CONFLICT)

    try:
        await draw.delete_draw(session, round_.id)
    except (TabbitRoundHasBallotsError, TabbitRoundHasJudgesError) as exc:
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


def _list_drawn_judges(
    details: DebateDetails,
    places: Sequence[JudgePlace],
) -> list[DrawnJudge]:
    """List the judges on a debate, from the chair down."""
    return [
        DrawnJudge(name=judge_place.judge.name, room=details.room, role=role)
        for role in JudgeRole
        for judge_place in places
        if judge_place.place == panels.Seat(debate_id=DebateId(details.id), role=role)
    ]
