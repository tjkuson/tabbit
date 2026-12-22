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

from tabbit.database.operations import announcement as announcement_crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import draw
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import motion as motion_crud
from tabbit.database.operations import panel as panel_crud
from tabbit.database.operations import round as crud
from tabbit.database.operations.announcement import TabbitChangesOutOfDateError
from tabbit.database.operations.announcement import TabbitDrawChangedError
from tabbit.database.operations.announcement import TabbitDrawUnannouncedError
from tabbit.database.operations.availability import count_available
from tabbit.database.operations.draw import TabbitRoundHasBallotsError
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import TabbitRoundSequenceTakenError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.judge import JudgePlace
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.session import SessionDep
from tabbit.debating import panels
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import Changes
from tabbit.debating.announcements import Unannounced
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import TabbitRoundUnfinishedError
from tabbit.debating.british_parliamentary import Turnout
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panels import DebateId
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas import announcement as schemas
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
@dataclass(frozen=True, slots=True)
class MovedDebateInWords:
    """A debate that is not in the room that was announced, as an announcer reads it."""

    announced_room_name: str
    room_name: str
    team_names: Sequence[str]
    judge_names: Sequence[str]


@final
@dataclass(frozen=True, slots=True)
class MovedJudgeInWords:
    """A judge who is not where they were announced, as an announcer reads it."""

    name: str
    announced_place: str
    place: str


@final
@dataclass(frozen=True, slots=True)
class ChangesInWords:
    """What has changed in a draw since it was announced, as an announcer reads it."""

    moved_debates: Sequence[MovedDebateInWords]
    moved_judges: Sequence[MovedJudgeInWords]


@final
class RoundForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: PositiveInt64


@final
class AnnouncementForm(BaseModel):
    """The draw as the page showed it, which the form sends back unchanged."""

    model_config = ConfigDict(extra="forbid")

    draw: Json[schemas.Announcement]


@final
class ChangesForm(BaseModel):
    """The changes as the page listed them, which the form sends back unchanged."""

    model_config = ConfigDict(extra="forbid")

    changes: Json[schemas.Changes]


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
    announcement = await announcement_crud.get_announcement(session, round_.id)
    match announcement:
        case Unannounced():
            is_announced = False
            changes = Changes(moved_debates=[], moved_judges=[])
            to_announce = ChangesInWords(moved_debates=[], moved_judges=[])
        case Announcement():
            is_announced = True
            changes = await announcement_crud.list_changes_since(
                session,
                round_.id,
                announcement,
            )
            judges = await judge_crud.list_judges_in_tournament(session, tournament.id)
            to_announce = _put_in_words(
                changes,
                announcement,
                _show_draw(debates, seats),
                debates,
                judges,
            )
        case _:  # pragma: no cover
            assert_never(announcement)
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
            "is_announced": is_announced,
            "changes": schemas.Changes.from_domain(changes),
            "to_announce": to_announce,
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
    """Show where every debate, team, and judge is, to project or print.

    The page can then be marked as what people have been told, unless it already is.
    """
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if len(debates) == 0:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    seats = await panel_crud.list_seats(session, round_.id)
    places = await panel_crud.list_judge_places(session, round_.id)
    announcement = await announcement_crud.get_announcement(session, round_.id)
    shown = _show_draw(debates, seats)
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
            "draw": schemas.Announcement.from_domain(shown),
            "is_as_announced": announcement == shown,
        },
    )


@rounds_router.post("/{round_id:int}/draw/announcement")
async def announce_draw(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[AnnouncementForm, Form()],
    session: SessionDep,
) -> Response:
    """Record that the draw has been announced, if it is still as the page gave it.

    If it is not, show what the people who saw that page have yet to be told. The
    draw is shown afterwards, because the page that was marked may be on a screen
    that everybody can see.
    """
    if not round_.progress.is_drawn:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    shown = form.draw.to_domain()
    try:
        await announcement_crud.announce_draw(session, round_.id, shown)
    except (TabbitJudgesNotFoundError, TabbitOtherDrawError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitDrawChangedError as exc:
        debates = await debate_crud.list_debate_details_in_round(session, round_.id)
        seats = await panel_crud.list_seats(session, round_.id)
        judges = await judge_crud.list_judges_in_tournament(session, tournament.id)
        now = _show_draw(debates, seats)
        return templates.TemplateResponse(
            request=request,
            name="draw_changed.html",
            context={
                "tournament": tournament,
                "round": round_,
                "to_announce": _put_in_words(exc.changes, shown, now, debates, judges),
                "draw": schemas.Announcement.from_domain(now),
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("draw_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/draw/announcement/changes")
async def announce_changes(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[ChangesForm, Form()],
    session: SessionDep,
) -> Response:
    """Record that the changes that the page listed have been announced.

    Nothing is recorded if those are not the changes there are now.
    """
    changes = form.changes.to_domain()
    try:
        await announcement_crud.announce_changes(session, round_.id, changes)
    except (TabbitDrawUnannouncedError, TabbitChangesOutOfDateError) as exc:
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


def _show_draw(
    debates: Sequence[DebateDetails],
    seats: Mapping[JudgeId, panels.Seat],
) -> Announcement:
    """Give a draw as a page shows it, which is what marking it as announced records."""
    return Announcement(
        room_names={DebateId(details.id): details.room.name for details in debates},
        seats=seats,
    )


def _put_in_words(
    changes: Changes,
    announcement: Announcement,
    now: Announcement,
    debates: Sequence[DebateDetails],
    judges: Sequence[Judge],
) -> ChangesInWords:
    """Name the teams, judges, and debates that a draw's changes are about.

    A debate that has moved is given with everybody who has to go to its new room.
    Where a judge is, a debate is named by its room: the one that was announced
    for where the judge was announced, and the one that it is in for where they
    are now.
    """
    teams_of = {details.id: details.teams.values() for details in debates}
    judge_names = {judge.id: judge.name for judge in judges}
    return ChangesInWords(
        moved_debates=[
            MovedDebateInWords(
                announced_room_name=debate.announced_room_name,
                room_name=debate.room_name,
                team_names=[team.name for team in teams_of[debate.debate_id]],
                judge_names=sorted(
                    judge_names[judge_id]
                    for judge_id in now.judges_on(debate.debate_id)
                ),
            )
            for debate in changes.moved_debates
        ],
        moved_judges=[
            MovedJudgeInWords(
                name=judge_names[judge.judge_id],
                announced_place=_describe_place(
                    judge.announced_place,
                    announcement.room_names,
                ),
                place=_describe_place(judge.place, now.room_names),
            )
            for judge in changes.moved_judges
        ],
    )


def _describe_place(place: panels.Place, room_names: Mapping[DebateId, str]) -> str:
    """Say where a judge is, naming a debate by its room."""
    match place:
        case panels.Seat(debate_id=debate_id, role=role):
            return f"{role.value.capitalize()} in {room_names[debate_id]}"
        case panels.Unplaced():
            return "Not on a debate"
        case _:  # pragma: no cover
            assert_never(place)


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
