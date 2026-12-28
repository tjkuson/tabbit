import http
from collections.abc import Collection
from collections.abc import Sequence
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import Form
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import panel as panel_crud
from tabbit.database.operations import preliminary_draw as draw
from tabbit.database.operations import team as team_crud
from tabbit.database.operations.announcement import is_any_preliminary_draw_announced
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.draw import TabbitRoundHasResultsError
from tabbit.database.operations.preliminary_draw import TabbitNoDrawInAdvanceError
from tabbit.database.operations.preliminary_draw import TabbitNoPreliminaryRoundsError
from tabbit.database.operations.preliminary_draw import TabbitTeamsChangeError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.formats import wsdc
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TabbitTeamsUnseededError
from tabbit.debating.teams import count_uneven_groups
from tabbit.debating.turnout import TabbitTeamCountError
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import DeleteDrawForm
from tabbit.http.views.forms import ShownDebate
from tabbit.http.views.templating import templates

preliminary_draw_router: Final = APIRouter(
    prefix="/tournaments/{slug}/preliminary-draw",
)


@preliminary_draw_router.get("")
async def preliminary_draw_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    session: SessionDep,
) -> Response:
    return await _show_preliminary_draw(
        request, session, tournament, rounds, refusals=[]
    )


async def _show_preliminary_draw(
    request: Request,
    session: AsyncSession,
    tournament: Tournament,
    rounds: Sequence[RoundDetails],
    *,
    refusals: Sequence[str],
) -> Response:
    preliminary = [round_ for round_ in rounds if round_.kind == RoundKind.PRELIMINARY]
    is_drawn = any(round_.progress.is_drawn for round_ in preliminary)
    if is_drawn:
        obstacles = await _list_reasons_to_keep_draw(session, tournament, preliminary)
    else:
        obstacles = await _list_reasons_not_to_draw(session, tournament)
    groups = {
        entry.team.id: entry.team.seeding_group
        for round_ in preliminary
        for entry in await list_team_availability(session, round_.id)
        if entry.is_available
    }
    revisions = await debate_crud.list_preliminary_revisions(session, tournament.id)
    is_announced = await is_any_preliminary_draw_announced(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="preliminary_draw.html",
        context={
            "tournament": tournament,
            "rounds": preliminary,
            "is_drawn": is_drawn,
            "is_announced": is_announced,
            "shown_debates": [
                ShownDebate(debate_id=debate_id, revision=revision)
                for debate_id, revision in revisions.items()
            ],
            "is_any_team_seeded": any(
                group != SeedingGroup.UNSEEDED for group in groups.values()
            ),
            "uneven_groups": count_uneven_groups([*groups.values()]),
            "refusals": refusals,
            "obstacles": obstacles,
        },
        status_code=(
            http.HTTPStatus.CONFLICT if len(refusals) > 0 else http.HTTPStatus.OK
        ),
    )


@preliminary_draw_router.post("")
async def draw_every_preliminary_round(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    session: SessionDep,
) -> Response:
    if not any(round_.progress.is_drawn for round_ in rounds):
        if len(await _list_reasons_not_to_draw(session, tournament)) > 0:
            return await _show_preliminary_draw(
                request,
                session,
                tournament,
                rounds,
                refusals=["The rounds have not been drawn."],
            )
        await draw.create_preliminary_draw(session, tournament.id)
    return RedirectResponse(
        request.url_for("preliminary_draw_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@preliminary_draw_router.post("/delete")
async def remove_preliminary_draw(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    form: Annotated[DeleteDrawForm, Form()],
    session: SessionDep,
) -> Response:
    revisions = await debate_crud.list_preliminary_revisions(session, tournament.id)
    try:
        form.check_draw(revisions)
        await draw.delete_preliminary_draw(session, tournament.id)
    except (
        TabbitOtherDrawError,
        TabbitNoDrawInAdvanceError,
        TabbitRoundHasResultsError,
        TabbitRoundHasJudgesError,
        TabbitLaterRoundDrawnError,
    ):
        refusal = (
            "Nothing was deleted, because the draw changed after you opened the page."
        )
        return await _show_preliminary_draw(
            request, session, tournament, rounds, refusals=[refusal]
        )

    return RedirectResponse(
        request.url_for("preliminary_draw_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _list_reasons_not_to_draw(
    session: AsyncSession,
    tournament: Tournament,
) -> list[str]:
    try:
        await draw.check_preliminary_draw(session, tournament.id)
    except TabbitNoDrawInAdvanceError:
        return ["This tournament draws each round on its own."]
    except TabbitNoPreliminaryRoundsError:
        return ["There are no preliminary rounds."]
    except TabbitTeamsChangeError as exc:
        names = await _name_teams(session, tournament, exc.team_ids)
        return [f"Only available for some of the rounds: {names}."]
    except TabbitTeamCountError as exc:
        if exc.team_count < exc.teams_per_debate:
            return ["There are not enough teams."]
        else:
            return [
                "With an odd number of teams, there have to be as many rounds as teams."
            ]
    except wsdc.TabbitTooManyRoundsError as exc:
        return [f"The most rounds that keep teams from meeting twice: {exc.most}."]
    except TabbitTeamsUnseededError as exc:
        names = await _name_teams(session, tournament, exc.team_ids)
        return [f"Without a seeding group, though other teams have one: {names}."]
    except TabbitRoomShortageError as exc:
        return [f"Rooms still needed in one of the rounds: {exc.missing_rooms}."]
    return []


async def _list_reasons_to_keep_draw(
    session: AsyncSession,
    tournament: Tournament,
    rounds: Sequence[RoundDetails],
) -> list[str]:
    try:
        await draw.check_preliminary_draw_deletion(session, tournament.id)
    except TabbitNoDrawInAdvanceError:
        return ["This tournament draws each round on its own."]
    except TabbitRoundHasResultsError:
        return ["The draw cannot be deleted while it has results."]
    except TabbitRoundHasJudgesError:
        with_judges = ", ".join(
            [
                round_.name
                for round_ in rounds
                if len(await panel_crud.list_seats(session, round_.id)) > 0
            ],
        )
        return [f"The draw cannot be deleted while it has judges in {with_judges}."]
    except TabbitLaterRoundDrawnError:
        return ["The draw cannot be deleted while an elimination round is drawn."]
    return []


async def _name_teams(
    session: AsyncSession,
    tournament: Tournament,
    team_ids: Collection[int],
) -> str:
    teams = await team_crud.list_team_details(session, tournament.id)
    return ", ".join(team.name for team in teams if team.id in team_ids)
