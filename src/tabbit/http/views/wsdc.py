"""What only WSDC tournaments have, apart from their results."""

import http
from collections.abc import Collection
from collections.abc import Sequence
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
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import panel as panel_crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.operations import wsdc_preliminary_draw as draw
from tabbit.database.operations.announcement import is_any_preliminary_draw_announced
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.draw import TabbitRoundHasResultsError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.operations.wsdc import TabbitBallotCountInUseError
from tabbit.database.operations.wsdc import TabbitDrawMethodInUseError
from tabbit.database.operations.wsdc_preliminary_draw import TabbitNoDrawInAdvanceError
from tabbit.database.operations.wsdc_preliminary_draw import (
    TabbitNoPreliminaryRoundsError,
)
from tabbit.database.operations.wsdc_preliminary_draw import TabbitTeamsChangeError
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.database.session import SessionDep
from tabbit.debating import wsdc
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


async def _get_regulations(tournament: TournamentDep) -> wsdc.Regulations:
    """Give a WSDC tournament's regulations, or say that there is no such page."""
    match tournament.regulations:
        case wsdc.Regulations():
            return tournament.regulations
        case _:
            raise HTTPException(http.HTTPStatus.NOT_FOUND)


type RegulationsDep = Annotated[wsdc.Regulations, Depends(_get_regulations)]

wsdc_router: Final = APIRouter(
    prefix="/tournaments/{slug}",
    dependencies=[Depends(_get_regulations)],
)


@final
class RegulationsForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draw_method: wsdc.DrawMethod
    ballot_count: wsdc.BallotCount


@wsdc_router.get("/regulations")
async def regulations_page(
    request: Request,
    tournament: TournamentDep,
    regulations: RegulationsDep,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="wsdc_regulations.html",
        context=_regulations_context(tournament, regulations, refusals=[]),
    )


@wsdc_router.post("/regulations")
async def change_regulations(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[RegulationsForm, Form()],
    session: SessionDep,
) -> Response:
    tournament_patch = TournamentPatch(
        draw_method=form.draw_method,
        ballot_count=form.ballot_count,
    )
    try:
        await crud.patch_tournament(session, tournament.id, tournament_patch)
    except TabbitDrawMethodInUseError:
        refusal = "A preliminary round is already drawn in another way."
    except TabbitBallotCountInUseError:
        refusal = (
            "An elimination round has teams that were ranked by how ballots are "
            "counted now."
        )
    else:
        return RedirectResponse(
            request.url_for("regulations_page", slug=tournament.slug),
            status_code=http.HTTPStatus.SEE_OTHER,
        )
    return templates.TemplateResponse(
        request=request,
        name="wsdc_regulations.html",
        context=_regulations_context(tournament, form, refusals=[refusal]),
        status_code=http.HTTPStatus.CONFLICT,
    )


def _regulations_context(
    tournament: Tournament,
    chosen: wsdc.Regulations | RegulationsForm,
    *,
    refusals: Sequence[str],
) -> dict[str, object]:
    return {
        "tournament": tournament,
        "chosen": chosen,
        "draw_methods": list(wsdc.DrawMethod),
        "ballot_counts": list(wsdc.BallotCount),
        "refusals": refusals,
    }


@wsdc_router.get("/preliminary-draw")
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


@wsdc_router.post("/preliminary-draw")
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


@wsdc_router.post("/preliminary-draw/delete")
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
