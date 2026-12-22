"""The grids of which teams, judges, and rooms are available for each round."""

import enum
import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Json
from pydantic import StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import announcement
from tabbit.database.operations import institution as institution_crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import judge_availability
from tabbit.database.operations import panel
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import room_allocation
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import team_availability
from tabbit.database.operations.availability import count_available
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.round import AvailableCounts
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import Unannounced
from tabbit.debating.british_parliamentary import Turnout
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import Progress
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

availability_router: Final = APIRouter(
    prefix="/tournaments/{slug}/availability/{grid}",
)

_OUT_OF_DATE: Final = "The tournament has changed since you opened the page."


@final
class Grid(enum.Enum):
    """Who or what each row of a grid is for."""

    TEAMS = "teams"
    JUDGES = "judges"
    ROOMS = "rooms"

    def can_change(self, progress: Progress) -> bool:
        """Say whether a round can still change. A drawn round has its teams."""
        match self:
            case Grid.TEAMS:
                return not progress.is_drawn
            case Grid.JUDGES | Grid.ROOMS:
                return not progress.is_finished
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True)
class Row:
    """A team, judge, or room, with details that help to tell it apart."""

    id: int
    name: str
    details: str

    @property
    def label(self) -> str:
        return self.name if self.details == "" else f"{self.name} ({self.details})"


@final
@dataclass(frozen=True, slots=True)
class RoundSummary:
    """Who and what a round can use, how many more it needs, and what has moved."""

    round: RoundDetails
    available: AvailableCounts
    moved_debates: int
    debates_without_chair: int
    absent_judges: int

    @property
    def missing_teams(self) -> int:
        return Turnout(self.available.teams).missing_teams

    @property
    def missing_chairs(self) -> int:
        """Count the chairs that the round is short of, before it is drawn."""
        debates = Turnout(self.available.teams).full_debates
        return max(debates - self.available.chairs, 0)

    @property
    def missing_rooms(self) -> int:
        return max(self._debates_to_hold - self.available.rooms, 0)

    @property
    def _debates_to_hold(self) -> int:
        if self.round.progress.is_drawn:
            return self.round.progress.missing_ballots
        return Turnout(self.available.teams).full_debates


async def _list_open_rounds(grid: Grid, rounds: RoundsDep) -> list[RoundDetails]:
    return [round_ for round_ in rounds if grid.can_change(round_.progress)]


type OpenRoundsDep = Annotated[list[RoundDetails], Depends(_list_open_rounds)]

type SearchText = Annotated[str, StringConstraints(strip_whitespace=True)]


@final
class TickForm(BaseModel):
    """Whether a box is ticked, and the rounds that the page shows.

    Browsers do not send a box that is not ticked, so a missing one means no.
    """

    model_config = ConfigDict(extra="forbid")

    is_available: bool = False
    shown_round_ids: Json[list[PositiveInt64]]


@final
class ManyTicksForm(BaseModel):
    """What to change the boxes to, in these rows, from one round to another."""

    model_config = ConfigDict(extra="forbid")

    is_available: bool
    row_ids: Json[list[PositiveInt64]]
    first_sequence: PositiveInt64
    last_sequence: PositiveInt64
    shown_round_ids: Json[list[PositiveInt64]]
    search: SearchText = ""


@availability_router.get("")
async def availability_page(
    request: Request,
    tournament: TournamentDep,
    open_rounds: OpenRoundsDep,
    grid: Grid,
    session: SessionDep,
    search: SearchText = "",
) -> Response:
    """Show who or what is available for each round that can still change."""
    rows = await _list_rows(session, tournament, grid)
    page = await _describe_page(session, tournament, open_rounds, grid, rows, search)
    return templates.TemplateResponse(
        request=request,
        name="availability.html",
        context={**page, "refusal": None},
    )


@availability_router.post("")
async def change_many(
    request: Request,
    tournament: TournamentDep,
    open_rounds: OpenRoundsDep,
    grid: Grid,
    form: Annotated[ManyTicksForm, Form()],
    session: SessionDep,
) -> Response:
    """Tick or untick many boxes, or none if one cannot change."""
    rows = await _list_rows(session, tournament, grid)
    has_every_row = {row.id for row in rows}.issuperset(form.row_ids)
    has_same_rounds = form.shown_round_ids == [round_.id for round_ in open_rounds]
    round_ids = [
        round_.id
        for round_ in open_rounds
        if form.first_sequence <= round_.sequence <= form.last_sequence
    ]
    if not has_every_row or not has_same_rounds:
        refusal = _OUT_OF_DATE
    elif len(round_ids) == 0:
        refusal = "The last round has to be the first one, or come after it."
    else:
        changes = dict.fromkeys(form.row_ids, form.is_available)
        refusal = await _change(session, grid, round_ids, changes)
    if refusal is None:
        url = request.url_for(
            "availability_page",
            slug=tournament.slug,
            grid=grid.value,
        )
        return RedirectResponse(
            url.include_query_params(search=form.search),
            status_code=http.HTTPStatus.SEE_OTHER,
        )

    page = await _describe_page(
        session,
        tournament,
        open_rounds,
        grid,
        rows,
        form.search,
    )
    return templates.TemplateResponse(
        request=request,
        name="availability.html",
        context={**page, "refusal": refusal},
        status_code=http.HTTPStatus.CONFLICT,
    )


@availability_router.post("/{row_id:int}/rounds/{round_id:int}")
async def change_one(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    open_rounds: OpenRoundsDep,
    grid: Grid,
    row_id: PositiveInt64,
    round_id: PositiveInt64,
    form: Annotated[TickForm, Form()],
    session: SessionDep,
) -> Response:
    """Tick or untick one box, and send back the new totals.

    The totals only fit under the rounds that the page shows, so if those have
    changed, the director is asked to reload it instead.
    """
    rows = await _list_rows(session, tournament, grid)
    open_round_ids = [round_.id for round_ in open_rounds]
    if round_id in open_round_ids and any(row.id == row_id for row in rows):
        changes = {row_id: form.is_available}
        refusal = await _change(session, grid, [round_id], changes)
    else:
        refusal = _OUT_OF_DATE

    if refusal is not None:
        row_names = [row.label for row in rows if row.id == row_id]
        round_names = [round_.name for round_ in rounds if round_.id == round_id]
        return templates.TemplateResponse(
            request=request,
            name="availability_refusal.html",
            context={"box": [*row_names, *round_names], "refusal": refusal},
            status_code=http.HTTPStatus.CONFLICT,
        )
    if form.shown_round_ids != open_round_ids:
        return templates.TemplateResponse(
            request=request,
            name="availability_out_of_date.html",
            headers={"HX-Retarget": "#out-of-date"},
        )

    summaries = await _summarise_rounds(session, tournament, open_rounds)
    return templates.TemplateResponse(
        request=request,
        name="availability_totals.html",
        context={"tournament": tournament, "rounds": summaries},
    )


async def _change(
    session: AsyncSession,
    grid: Grid,
    round_ids: Sequence[int],
    changes: Mapping[int, bool],
) -> str | None:
    """Save the changes, or say why they were all refused."""
    match grid:
        case Grid.TEAMS:
            change = team_availability.change_team_availability
        case Grid.JUDGES:
            change = judge_availability.change_judge_availability
        case Grid.ROOMS:
            change = room_allocation.change_room_availability
        case _:  # pragma: no cover
            assert_never(grid)
    try:
        await change(session, round_ids, changes)
    except TabbitRoomShortageError as exc:
        return (
            f"Every debate needs a room, so {exc.missing_rooms} more must be "
            "available first."
        )
    return None


async def _describe_page(
    session: AsyncSession,
    tournament: Tournament,
    open_rounds: Sequence[RoundDetails],
    grid: Grid,
    rows: Sequence[Row],
    search: str,
) -> dict[str, object]:
    """Gather what the page shows. Only the rows that match the search are listed."""
    return {
        "tournament": tournament,
        "grid": grid,
        "rounds": await _summarise_rounds(session, tournament, open_rounds),
        "rows": [row for row in rows if search.casefold() in row.label.casefold()],
        "absences": await _list_absences(session, tournament, grid),
        "search": search,
    }


async def _summarise_rounds(
    session: AsyncSession,
    tournament: Tournament,
    open_rounds: Sequence[RoundDetails],
) -> list[RoundSummary]:
    counts = await count_available(session, tournament.id)
    summaries = []
    for round_ in open_rounds:
        moved_debates = await _count_moved_debates(session, round_.id)
        without_chair = await panel.count_debates_without_chair(session, round_.id)
        absent_judges = await panel.count_absent_judges(session, round_.id)
        summary = RoundSummary(
            round=round_,
            available=counts[round_.id],
            moved_debates=moved_debates,
            debates_without_chair=without_chair,
            absent_judges=absent_judges,
        )
        summaries.append(summary)
    return summaries


async def _count_moved_debates(session: AsyncSession, round_id: int) -> int:
    """Count a round's debates that are not in the room that was announced."""
    announced = await announcement.get_announcement(session, round_id)
    match announced:
        case Unannounced():
            return 0
        case Announcement():
            changes = await announcement.list_changes_since(
                session,
                round_id,
                announced,
            )
            return len(changes.moved_debates)
        case _:  # pragma: no cover
            assert_never(announced)


async def _list_absences(
    session: AsyncSession,
    tournament: Tournament,
    grid: Grid,
) -> set[tuple[int, int]]:
    """List the round ID and row ID of every box that is not ticked."""
    match grid:
        case Grid.TEAMS:
            list_absences = team_availability.list_team_absences
        case Grid.JUDGES:
            list_absences = judge_availability.list_judge_absences
        case Grid.ROOMS:
            list_absences = room_allocation.list_room_absences
        case _:  # pragma: no cover
            assert_never(grid)
    return await list_absences(session, tournament.id)


async def _list_rows(
    session: AsyncSession,
    tournament: Tournament,
    grid: Grid,
) -> list[Row]:
    match grid:
        case Grid.TEAMS:
            teams = await team_crud.list_team_details(session, tournament.id)
            return [
                Row(
                    id=team.id,
                    name=team.name,
                    details=", ".join(speaker.name for speaker in team.speakers),
                )
                for team in teams
            ]
        case Grid.JUDGES:
            judges = await judge_crud.list_judges_in_tournament(session, tournament.id)
            institutions = await institution_crud.list_institutions_in_tournament(
                session,
                tournament.id,
            )
            names = {institution.id: institution.name for institution in institutions}
            return [
                Row(id=judge.id, name=judge.name, details=_describe_judge(judge, names))
                for judge in judges
            ]
        case Grid.ROOMS:
            rooms = await room_crud.list_rooms_in_tournament(session, tournament.id)
            return [Row(id=room.id, name=room.name, details="") for room in rooms]
        case _:  # pragma: no cover
            assert_never(grid)


def _describe_judge(judge: Judge, institution_names: Mapping[int, str]) -> str:
    """Give a judge's institution and role, as two judges can have the same name."""
    if judge.institution_id is None:
        return judge.highest_role.value
    return f"{institution_names[judge.institution_id]}, {judge.highest_role.value}"
