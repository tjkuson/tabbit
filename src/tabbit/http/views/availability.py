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
from tabbit.database.operations import breaks
from tabbit.database.operations import institution as institution_crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import judge_availability
from tabbit.database.operations import panel
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import room_allocation
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import team_availability
from tabbit.database.operations.availability import count_available
from tabbit.database.operations.draw_schedule import is_drawn_in_advance
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.round import AvailableCounts
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import Unannounced
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import RoundKind
from tabbit.debating.turnout import Turnout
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
    TEAMS = "teams"
    JUDGES = "judges"
    ROOMS = "rooms"

    def can_change(self, round_: RoundDetails) -> bool:
        match self:
            case Grid.TEAMS:
                is_preliminary = round_.kind == RoundKind.PRELIMINARY
                return is_preliminary and not round_.progress.is_drawn
            case Grid.JUDGES | Grid.ROOMS:
                return not round_.progress.is_finished
            case _:  # pragma: no cover
                assert_never(self)


@final
@dataclass(frozen=True, slots=True)
class Row:
    id: int
    name: str
    details: str

    @property
    def label(self) -> str:
        return self.name if self.details == "" else f"{self.name} ({self.details})"


@final
@dataclass(frozen=True, slots=True)
class RoundSummary:
    round: RoundDetails
    available: AvailableCounts
    turnout: Turnout
    is_drawn_with_others: bool
    moved_debates: int
    debates_without_chair: int
    absent_judges: int

    @property
    def missing_teams(self) -> int:
        """Count the teams that the round is short of, before it is drawn on its own.

        Teams can take turns to miss a round if every round is drawn at once.
        """
        if self.round.progress.is_drawn or self.is_drawn_with_others:
            return 0
        return self.turnout.missing_teams

    @property
    def missing_chairs(self) -> int:
        """Count the chairs that the round is short of, before it is drawn."""
        return max(self.turnout.full_debates - self.available.chairs, 0)

    @property
    def missing_rooms(self) -> int:
        return max(self._debates_to_hold - self.available.rooms, 0)

    @property
    def _debates_to_hold(self) -> int:
        if self.round.progress.is_drawn:
            return self.round.progress.to_be_held
        else:
            return self.turnout.full_debates


async def _list_open_rounds(grid: Grid, rounds: RoundsDep) -> list[RoundDetails]:
    return [round_ for round_ in rounds if grid.can_change(round_)]


type OpenRoundsDep = Annotated[list[RoundDetails], Depends(_list_open_rounds)]

type SearchText = Annotated[str, StringConstraints(strip_whitespace=True)]


@final
class OneTickForm(BaseModel):
    """Whether a box is ticked, and the rounds that the page shows.

    Browsers do not send a box that is not ticked, so a missing one means no.
    """

    model_config = ConfigDict(extra="forbid")

    is_available: bool = False
    shown_round_ids: Json[list[PositiveInt64]]


@final
class ManyTicksForm(BaseModel):
    """What to change the boxes to, in these rows, from one round to another.

    The rounds are given by their position among those that the page shows.
    """

    model_config = ConfigDict(extra="forbid")

    is_available: bool
    row_ids: Json[list[PositiveInt64]]
    first_position: PositiveInt64
    last_position: PositiveInt64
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
        for position, round_ in enumerate(open_rounds, start=1)
        if form.first_position <= position <= form.last_position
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
    form: Annotated[OneTickForm, Form()],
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
    return {
        "tournament": tournament,
        "grid": grid,
        "rounds": await _summarise_rounds(session, tournament, open_rounds),
        "rows": [row for row in rows if search.casefold() in row.label.casefold()],
        "absences": await _list_absences(session, tournament, grid),
        "not_in_judge_break": await _list_judges_not_in_judge_break(
            session,
            tournament,
            grid,
        ),
        "withdrawals": await _list_withdrawals(session, tournament, grid),
        "search": search,
    }


async def _summarise_rounds(
    session: AsyncSession,
    tournament: Tournament,
    open_rounds: Sequence[RoundDetails],
) -> list[RoundSummary]:
    counts = await count_available(session, tournament.id)
    is_in_advance = await is_drawn_in_advance(session, tournament.id)
    summaries = []
    for round_ in open_rounds:
        teams = await _count_teams(session, round_, counts[round_.id])
        moved_debates = await _count_moved_debates(session, round_.id)
        without_chair = await panel.count_debates_without_chair(session, round_.id)
        absent_judges = await panel.count_absent_judges(session, round_.id)
        summary = RoundSummary(
            round=round_,
            available=counts[round_.id],
            turnout=Turnout(teams, tournament.format.rules.teams_per_debate),
            is_drawn_with_others=(
                is_in_advance and round_.kind == RoundKind.PRELIMINARY
            ),
            moved_debates=moved_debates,
            debates_without_chair=without_chair,
            absent_judges=absent_judges,
        )
        summaries.append(summary)
    return summaries


async def _count_teams(
    session: AsyncSession,
    round_: RoundDetails,
    available: AvailableCounts,
) -> int:
    if round_.kind == RoundKind.PRELIMINARY or round_.progress.is_drawn:
        return available.teams

    return await breaks.count_teams_to_draw(session, round_.id)


async def _count_moved_debates(session: AsyncSession, round_id: int) -> int:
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
            changed_debates = changes.changed_debates.values()
            return sum(changed.has_moved for changed in changed_debates)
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


async def _list_withdrawals(
    session: AsyncSession,
    tournament: Tournament,
    grid: Grid,
) -> set[tuple[int, int]]:
    """List the round ID and row ID of every box that a withdrawal rules out."""
    match grid:
        case Grid.TEAMS:
            return await team_availability.list_withdrawn_teams(session, tournament.id)
        case Grid.JUDGES | Grid.ROOMS:
            return set()
        case _:  # pragma: no cover
            assert_never(grid)


async def _list_judges_not_in_judge_break(
    session: AsyncSession,
    tournament: Tournament,
    grid: Grid,
) -> set[tuple[int, int]]:
    """List the round ID and row ID of every box that the judge break rules out."""
    match grid:
        case Grid.TEAMS | Grid.ROOMS:
            return set()
        case Grid.JUDGES:
            return await judge_availability.list_judges_not_in_judge_break(
                session,
                tournament.id,
            )
        case _:  # pragma: no cover
            assert_never(grid)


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
            judges = await judge_crud.list_judges(session, tournament.id)
            institutions = await institution_crud.list_institutions(
                session,
                tournament.id,
            )
            names = {institution.id: institution.name for institution in institutions}
            return [
                Row(id=judge.id, name=judge.name, details=_describe_judge(judge, names))
                for judge in judges
            ]
        case Grid.ROOMS:
            rooms = await room_crud.list_rooms(session, tournament.id)
            return [Row(id=room.id, name=room.name, details="") for room in rooms]
        case _:  # pragma: no cover
            assert_never(grid)


def _describe_judge(judge: Judge, institution_names: Mapping[int, str]) -> str:
    if judge.institution_id is None:
        return judge.highest_role.value
    return f"{institution_names[judge.institution_id]}, {judge.highest_role.value}"
