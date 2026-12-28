import functools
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
from pydantic import Field
from pydantic import Json
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import announcement as announcement_crud
from tabbit.database.operations import breaks as breaks_crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import draw
from tabbit.database.operations import feedback as feedback_crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import judge_break as judge_break_crud
from tabbit.database.operations import judge_score as score_crud
from tabbit.database.operations import motion as motion_crud
from tabbit.database.operations import panel as panel_crud
from tabbit.database.operations import round as crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations.announcement import TabbitDrawChangedError
from tabbit.database.operations.availability import count_available
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.draw import TabbitBreaksOutOfDateError
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.draw import TabbitRoundHasResultsError
from tabbit.database.operations.draw_schedule import get_draw_schedule
from tabbit.database.operations.room_allocation import list_debates_without_rooms
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import TabbitRoundInDrawnBreakError
from tabbit.database.operations.round import TabbitRoundMissedByTeamError
from tabbit.database.operations.round import TabbitRoundSequenceTakenError
from tabbit.database.operations.team import TabbitTeamsNotFoundError
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.judge import JudgePlace
from tabbit.database.schemas.room import Room
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.round import RoundPatch
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating import panels
from tabbit.debating.announcements import AnnouncedDebate
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import ChangedDebate
from tabbit.debating.announcements import Changes
from tabbit.debating.announcements import DeletedTeam
from tabbit.debating.announcements import SeatInRoom
from tabbit.debating.announcements import Unannounced
from tabbit.debating.debates import AnyPosition
from tabbit.debating.debates import DebateId
from tabbit.debating.elimination import NotReadyToDraw
from tabbit.debating.elimination import ReadyToDraw
from tabbit.debating.elimination import TabbitBreakRoundNotReadyError
from tabbit.debating.elimination import TabbitRoundWithoutCategoryError
from tabbit.debating.elimination import list_teams_in_multiple_debates
from tabbit.debating.formats import TabbitNoPreparedRoundsError
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panel_sizes import TabbitEvenPanelError
from tabbit.debating.positions import TabbitPositionsNotInFormatError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import Adjudication
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import PreparationChoice
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.rounds import TabbitRoundUnfinishedError
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TabbitTeamInMultipleDebatesError
from tabbit.debating.teams import TabbitTeamsUnseededError
from tabbit.debating.teams import count_uneven_groups
from tabbit.debating.turnout import TabbitTeamCountError
from tabbit.debating.turnout import Turnout
from tabbit.http.api.schemas import announcement as schemas
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.round import KeptBreak
from tabbit.http.views.dependencies import BreakDebateNamesDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.formats import describe_results
from tabbit.http.views.formats import list_result_pages
from tabbit.http.views.formats import list_unopposed_teams
from tabbit.http.views.forms import DeleteDrawForm
from tabbit.http.views.forms import ShownDebate
from tabbit.http.views.forms import ShownSeat
from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)

rounds_router: Final = APIRouter(prefix="/tournaments/{slug}/rounds")


@final
@dataclass(frozen=True, slots=True)
class DrawnTeam:
    name: str
    room: Room
    position: AnyPosition


@final
@dataclass(frozen=True, slots=True)
class DrawnJudge:
    name: str
    room: Room
    role: JudgeRole


@final
@dataclass(frozen=True, slots=True)
class DebateInWords:
    room_name: str
    team_names: Mapping[AnyPosition, str]
    judge_names: Sequence[str]


@final
@dataclass(frozen=True, slots=True)
class ChangedDebateInWords:
    announced: DebateInWords
    now: DebateInWords


@final
@dataclass(frozen=True, slots=True)
class MovedJudgeInWords:
    name: str
    announced_place: str
    place: str


@final
@dataclass(frozen=True, slots=True)
class ChangesInWords:
    changed_debates: Sequence[ChangedDebateInWords]
    called_off_debates: Sequence[ChangedDebateInWords]
    unannounced_debates: Sequence[DebateInWords]
    moved_judges: Sequence[MovedJudgeInWords]


@final
class RoundForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: PositiveInt64


@final
class EliminationRoundForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: PositiveInt64
    name: NonBlankStr


@final
class AdjudicationForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adjudication: Adjudication


@final
class PreparationForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preparation_choice: PreparationChoice


@final
class SmallestPanelForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    smallest_panel: PositiveInt64


@final
class AnnouncementForm(BaseModel):
    """The draw as the page showed it, which the form sends back unchanged."""

    model_config = ConfigDict(extra="forbid")

    draw: Json[schemas.ShownDraw]


@final
class DrawForm(BaseModel):
    """The breaks that stand, though the page said that they are out of date."""

    model_config = ConfigDict(extra="forbid")

    kept_breaks: list[Json[KeptBreak]] = Field(default_factory=list)


@rounds_router.post("")
async def add_preliminary_round(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    form: Annotated[RoundForm, Form()],
    session: SessionDep,
) -> Response:
    round_create = RoundCreate(
        tournament_id=tournament.id,
        sequence=form.sequence,
        name=f"Round {form.sequence}",
        abbreviation=None,
        kind=RoundKind.PRELIMINARY,
        adjudication=Adjudication.OPEN,
    )
    return await _add_round(request, session, tournament, rounds, round_create)


@rounds_router.post("/elimination")
async def add_elimination_round(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    form: Annotated[EliminationRoundForm, Form()],
    session: SessionDep,
) -> Response:
    round_create = RoundCreate(
        tournament_id=tournament.id,
        sequence=form.sequence,
        name=form.name,
        abbreviation=None,
        kind=RoundKind.ELIMINATION,
        adjudication=Adjudication.OPEN,
    )
    return await _add_round(request, session, tournament, rounds, round_create)


@rounds_router.get("/{round_id:int}")
async def round_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    round_: RoundDep,
    debate_names: BreakDebateNamesDep,
    session: SessionDep,
) -> Response:
    return await _show_round(
        request, session, tournament, rounds, round_, debate_names, refusals=[]
    )


async def _show_round(
    request: Request,
    session: AsyncSession,
    tournament: Tournament,
    rounds: Sequence[RoundDetails],
    round_: RoundDetails,
    debate_names: Mapping[int, str],
    *,
    refusals: Sequence[str],
) -> Response:
    counts = await count_available(session, tournament.id)
    available = counts[round_.id]
    motion_count = await motion_crud.count_motions(session, round_.id)
    score_change_count = await score_crud.count_score_changes_after_round(
        session,
        round_.id,
    )
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    seats = await panel_crud.list_seats(session, round_.id)
    judges_with_feedback = await feedback_crud.list_judges_with_feedback(
        session,
        round_.id,
    )
    without_chair = await panel_crud.count_debates_without_chair(session, round_.id)
    with_places_left = await panel_crud.list_panels_with_places_left(
        session,
        round_.id,
    )
    absent_judges = await panel_crud.count_absent_judges(session, round_.id)
    with_unaccepted = await panel_crud.count_debates_with_unaccepted_conflicts(
        session,
        round_.id,
    )
    missing_feedback = await feedback_crud.list_missing_feedback(session, round_.id)
    now = await announcement_crud.get_draw(session, round_.id)
    announcement = await announcement_crud.get_announcement(session, round_.id)
    match announcement:
        case Unannounced():
            is_announced = False
            changes = Changes()
        case Announcement():
            is_announced = True
            changes = announcement.changes_to(now)
        case _:  # pragma: no cover
            assert_never(announcement)
    teams = await team_crud.list_teams(session, tournament.id)
    judges = await judge_crud.list_judges(session, tournament.id)
    status = http.HTTPStatus.CONFLICT if len(refusals) > 0 else http.HTTPStatus.OK
    context = {
        "tournament": tournament,
        "round": round_,
        "refusals": refusals,
        "drawn_later": _list_rounds_drawn_later(rounds, round_),
        "adjudications": list(Adjudication),
        "preparation_choices": list(PreparationChoice),
        "motion_count": motion_count,
        "score_change_count": score_change_count,
        "available": available,
        "positions": tournament.format.rules.positions,
        "result_pages": {
            details.id: list_result_pages(details, tournament.format)
            for details in debates
        },
        "results": {
            details.id: describe_results(details.debate) for details in debates
        },
        "panels_with_places_left": len(with_places_left),
        "debates": debates,
        "without_rooms": await list_debates_without_rooms(session, round_.id),
        "missing": [details for details in debates if not details.is_decided],
        "entered": [details for details in debates if details.is_decided],
        "is_announced": is_announced,
        "has_changes": changes != Changes(),
        "draw": schemas.ShownDraw.from_domain(now.to_attend),
        "to_announce": _put_in_words(changes, teams, judges),
        "debates_without_chair": without_chair,
        "absent_judges": absent_judges,
        "debates_with_unaccepted_conflicts": with_unaccepted,
        "missing_feedback": len(missing_feedback),
        "judges_with_feedback": judges_with_feedback,
        "shown_debates": [
            ShownDebate(debate_id=details.id, revision=details.revision)
            for details in debates
        ],
        "seats": [
            ShownSeat(judge_id=judge_id, debate_id=seat.debate_id, role=seat.role)
            for judge_id, seat in seats.items()
        ],
    }
    match round_.kind:
        case RoundKind.PRELIMINARY:
            schedule = await get_draw_schedule(session, tournament.id)
            earlier = rounds[: rounds.index(round_)]
            is_seeded = isinstance(schedule, DrawnRoundByRound) and schedule.is_seeded(
                len(earlier),
            )
            teams_to_seed = (
                await _list_available_teams(session, round_) if is_seeded else []
            )
            return templates.TemplateResponse(
                request=request,
                name="round.html",
                context={
                    **context,
                    "turnout": Turnout(
                        available.teams,
                        tournament.format.rules.teams_per_debate,
                    ),
                    "to_do_first": _list_rounds_to_do_first(schedule, earlier),
                    "unseeded_teams": [
                        team
                        for team in teams_to_seed
                        if team.seeding_group == SeedingGroup.UNSEEDED
                    ],
                    "uneven_groups": count_uneven_groups(
                        [team.seeding_group for team in teams_to_seed]
                    ),
                    "is_drawn_in_advance": schedule == DrawnInAdvance(),
                },
                status_code=status,
            )
        case RoundKind.ELIMINATION:
            breaking_judges = await judge_break_crud.list_breaking_judges(
                session,
                tournament.id,
            )
            if round_.progress.is_drawn:
                debates_context = {
                    "debate_names": debate_names,
                    "details_of": {details.id: details for details in debates},
                }
            else:
                debates_context = await _describe_draw_to_come(session, rounds, round_)
            return templates.TemplateResponse(
                request=request,
                name="elimination_round.html",
                context={
                    **context,
                    **debates_context,
                    "breaking_judge_count": len(breaking_judges),
                },
                status_code=status,
            )
        case _:  # pragma: no cover
            assert_never(round_.kind)


@rounds_router.post("/{round_id:int}/adjudication")
async def change_adjudication(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[AdjudicationForm, Form()],
    session: SessionDep,
) -> Response:
    round_patch = RoundPatch(adjudication=form.adjudication)
    await crud.patch_round(session, round_.id, round_patch)
    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/preparation")
async def change_preparation(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[PreparationForm, Form()],
    session: SessionDep,
) -> Response:
    round_patch = RoundPatch(preparation_choice=form.preparation_choice)
    try:
        await crud.patch_round(session, round_.id, round_patch)
    except TabbitNoPreparedRoundsError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/smallest-panel")
async def change_smallest_panel(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[SmallestPanelForm, Form()],
    session: SessionDep,
) -> Response:
    round_patch = RoundPatch(smallest_panel=form.smallest_panel)
    try:
        await crud.patch_round(session, round_.id, round_patch)
    except TabbitEvenPanelError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/draw")
async def draw_round(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    round_: RoundDep,
    debate_names: BreakDebateNamesDep,
    form: Annotated[DrawForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await draw.create_draw(
            session,
            round_.id,
            kept_breaks={
                kept.break_category_id: kept.team_ids for kept in form.kept_breaks
            },
        )
    except TabbitRoundDrawnError:
        logger.info("The round is already drawn.", extra={"round_id": round_.id})
    except TabbitBreaksOutOfDateError:
        refusal = (
            "The round has not been drawn, because of a break that is out of date."
        )
        return await _show_round(
            request,
            session,
            tournament,
            rounds,
            round_,
            debate_names,
            refusals=[refusal],
        )
    except (
        TabbitDrawnInAdvanceError,
        TabbitRoundUnfinishedError,
        TabbitPreliminaryRoundUnfinishedError,
        TabbitRoundWithoutCategoryError,
        TabbitBreakRoundNotReadyError,
        TabbitTeamInMultipleDebatesError,
        TabbitTeamCountError,
        TabbitTeamsUnseededError,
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
    debate_names: BreakDebateNamesDep,
    session: SessionDep,
) -> Response:
    """Show where every debate, team, and judge is, to project or print."""
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if len(debates) == 0:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    places = await panel_crud.list_judge_places(session, round_.id)
    now = await announcement_crud.get_draw(session, round_.id)
    announcement = await announcement_crud.get_announcement(session, round_.id)
    match announcement:
        case Unannounced():
            is_as_announced = False
        case Announcement():
            is_as_announced = announcement.changes_to(now) == Changes()
        case _:  # pragma: no cover
            assert_never(announcement)
    to_show = [details for details in debates if not details.is_forfeit]
    panel_of = {details.id: _list_drawn_judges(details, places) for details in to_show}
    return templates.TemplateResponse(
        request=request,
        name="draw.html",
        context={
            "tournament": tournament,
            "round": round_,
            "positions": tournament.format.rules.positions,
            "debates": to_show,
            "debate_names": debate_names,
            "teams": [
                DrawnTeam(name=team.name, room=details.room, position=position)
                for details in to_show
                for position, team in details.teams.items()
            ],
            "unopposed_teams": [
                team for details in debates for team in list_unopposed_teams(details)
            ],
            "panel_of": panel_of,
            "judges": [judge for panel in panel_of.values() for judge in panel],
            "draw": schemas.ShownDraw.from_domain(now.to_attend),
            "is_as_announced": is_as_announced,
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

    The draw is shown afterwards, because the page that was marked may be on a
    screen that everybody can see.
    """
    if not round_.progress.is_drawn:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    try:
        await announcement_crud.announce_draw(session, round_.id, form.draw.to_domain())
    except (
        TabbitPositionsNotInFormatError,
        TabbitTeamsNotFoundError,
        TabbitJudgesNotFoundError,
        TabbitOtherDrawError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitDrawChangedError as exc:
        teams = await team_crud.list_teams(session, tournament.id)
        judges = await judge_crud.list_judges(session, tournament.id)
        now = await announcement_crud.get_draw(session, round_.id)
        return templates.TemplateResponse(
            request=request,
            name="draw_changed.html",
            context={
                "tournament": tournament,
                "round": round_,
                "to_announce": _put_in_words(exc.changes, teams, judges),
                "draw": schemas.ShownDraw.from_domain(now.to_attend),
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("draw_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/draw/delete")
async def remove_draw(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    round_: RoundDep,
    debate_names: BreakDebateNamesDep,
    form: Annotated[DeleteDrawForm, Form()],
    session: SessionDep,
) -> Response:
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    try:
        form.check_draw({debate.id: debate.revision for debate in debates})
        await draw.delete_draw(session, round_.id)
    except (
        TabbitOtherDrawError,
        TabbitRoundHasResultsError,
        TabbitRoundHasJudgesError,
        TabbitDrawnInAdvanceError,
        TabbitLaterRoundDrawnError,
    ):
        refusal = (
            "Nothing was deleted, because the draw changed after you opened the page."
        )
        return await _show_round(
            request,
            session,
            tournament,
            rounds,
            round_,
            debate_names,
            refusals=[refusal],
        )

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
    try:
        await crud.delete_round(session, round_.id)
    except (
        TabbitRoundDrawnError,
        TabbitRoundInDrawnBreakError,
        TabbitRoundMissedByTeamError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tournament_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _add_round(
    request: Request,
    session: AsyncSession,
    tournament: Tournament,
    rounds: Sequence[RoundDetails],
    round_create: RoundCreate,
) -> Response:
    try:
        await crud.create_round(session, round_create)
    except TabbitRoundSequenceTakenError as exc:
        is_sent_twice = any(
            round_.kind == round_create.kind
            and round_.sequence == round_create.sequence
            and round_.name == round_create.name
            for round_ in rounds
        )
        if not is_sent_twice:
            raise HTTPException(http.HTTPStatus.CONFLICT) from exc
        logger.info(
            "The round already exists.",
            extra={"tournament_id": tournament.id, "sequence": round_create.sequence},
        )
    except (TabbitLaterRoundDrawnError, TabbitDrawnInAdvanceError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tournament_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _describe_draw_to_come(
    session: AsyncSession,
    rounds: Sequence[RoundDetails],
    round_: RoundDetails,
) -> dict[str, object]:
    planned = await breaks_crud.plan_round(session, round_.id)
    categories = [planned_category.category for planned_category in planned]
    ready = {}
    not_ready = {}
    for planned_category in planned:
        plan = planned_category.plan
        match plan:
            case ReadyToDraw():
                ready[planned_category.category.id] = plan
            case NotReadyToDraw():
                not_ready[planned_category.category.id] = plan
            case _:  # pragma: no cover
                assert_never(plan)
    ready_categories = [category for category in categories if category.id in ready]
    overtaken = await breaks_crud.list_overtaken_breaks(
        session,
        [category.id for category in ready_categories],
    )
    is_in_drawn_break = await crud.is_round_in_drawn_break(session, round_.id)
    teams = await team_crud.list_team_details(session, round_.tournament_id)
    in_multiple_debates = list_teams_in_multiple_debates(ready.values())
    unfinished_rounds = [
        other
        for other in rounds
        if other.kind == RoundKind.PRELIMINARY and not other.progress.is_finished
    ]
    can_be_drawn = (
        len(ready) > 0
        and len(not_ready) == 0
        and len(unfinished_rounds) == 0
        and len(in_multiple_debates) == 0
    )
    return {
        "is_in_drawn_break": is_in_drawn_break,
        "overtaken_breaks": overtaken,
        "kept_breaks": [
            KeptBreak(
                break_category_id=category_id,
                team_ids=[team.id for team in made.teams],
            )
            for category_id, made in overtaken.items()
        ],
        "unfinished_rounds": unfinished_rounds,
        "categories": categories,
        "ready": ready,
        "not_ready": not_ready,
        "can_be_drawn": can_be_drawn,
        "debates_to_draw": sum(len(plan.team_ids) for plan in ready.values()),
        "teams_in_multiple_debates": [
            team.name for team in teams if team.id in in_multiple_debates
        ],
    }


def _list_rounds_to_do_first(
    schedule: DrawSchedule,
    earlier: Sequence[RoundDetails],
) -> list[RoundDetails]:
    """List the earlier rounds that a preliminary round cannot be drawn without."""
    match schedule:
        case DrawnInAdvance():
            return []
        case DrawnRoundByRound() if schedule.is_seeded(len(earlier)):
            return [other for other in earlier if not other.progress.is_drawn]
        case DrawnRoundByRound():
            return [other for other in earlier if not other.progress.is_finished]
        case _:  # pragma: no cover
            assert_never(schedule)


async def _list_available_teams(
    session: AsyncSession,
    round_: RoundDetails,
) -> list[Team]:
    availability = await list_team_availability(session, round_.id)
    return [entry.team for entry in availability if entry.is_available]


def _list_rounds_drawn_later(
    rounds: Sequence[RoundDetails],
    round_: RoundDetails,
) -> list[RoundDetails]:
    later = rounds[rounds.index(round_) + 1 :]
    return [other for other in later if other.progress.is_drawn]


def _put_in_words(
    changes: Changes,
    teams: Sequence[Team],
    judges: Sequence[Judge],
) -> ChangesInWords:
    """Name the teams and judges that a draw's changes are about."""
    team_names = {team.id: team.name for team in teams}
    judge_names = {JudgeId(judge.id): judge.name for judge in judges}
    describe = functools.partial(
        _describe_debate,
        team_names={DeletedTeam: "Deleted team"} | team_names,
        judge_names=judge_names,
    )

    def compare(changed: ChangedDebate) -> ChangedDebateInWords:
        return ChangedDebateInWords(
            announced=describe(changed.announced),
            now=describe(changed.now.to_announced()),
        )

    return ChangesInWords(
        changed_debates=[
            compare(changed) for changed in changes.changed_debates.values()
        ],
        called_off_debates=[
            compare(called_off) for called_off in changes.called_off_debates.values()
        ],
        unannounced_debates=[
            describe(debate.to_announced())
            for debate in changes.unannounced_debates.values()
        ],
        moved_judges=[
            MovedJudgeInWords(
                name=judge_names[judge_id],
                announced_place=_describe_place(moved.announced_place),
                place=_describe_place(moved.place),
            )
            for judge_id, moved in changes.moved_judges.items()
        ],
    )


def _describe_debate(
    debate: AnnouncedDebate,
    team_names: Mapping[int | DeletedTeam, str],
    judge_names: Mapping[JudgeId, str],
) -> DebateInWords:
    return DebateInWords(
        room_name=debate.room_name,
        team_names={
            position: team_names[team_id]
            for position, team_id in debate.team_ids.items()
        },
        judge_names=sorted(judge_names[judge_id] for judge_id in debate.judge_roles),
    )


def _describe_place(place: SeatInRoom | panels.Unplaced) -> str:
    match place:
        case SeatInRoom(seat=seat, room_name=room_name):
            return f"{seat.role.value.capitalize()} in {room_name}"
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
