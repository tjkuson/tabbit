import http
import itertools
from typing import Annotated
from typing import Final
from typing import final

from fastapi import APIRouter
from fastapi import Form
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.operations.tournament import TabbitSlugTakenError
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.session import SessionDep
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.tournament import Slug
from tabbit.http.views.dependencies import CurrentRoundDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

tournaments_router: Final = APIRouter()


@final
class TournamentForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    slug: Slug
    rounds: Annotated[int, Field(ge=1, le=20)]


@tournaments_router.get("/")
async def tournaments_page(request: Request, session: SessionDep) -> Response:
    """Show every tournament, and a form to add one."""
    tournaments = await crud.list_all_tournaments(session)
    return templates.TemplateResponse(
        request=request,
        name="tournaments.html",
        context={"tournaments": tournaments, "refused": None},
    )


@tournaments_router.post("/")
async def add_tournament(
    request: Request,
    form: Annotated[TournamentForm, Form()],
    session: SessionDep,
) -> Response:
    """Add a tournament and its rounds, unless its slug is taken."""
    tournament_create = TournamentCreate(
        name=form.name,
        abbreviation=None,
        slug=form.slug,
        same_institution_rule=SameInstitutionRule.NEVER,
        panel_institution_rule=PanelInstitutionRule.AVOID,
    )
    try:
        tournament = await crud.create_tournament(session, tournament_create)
    except TabbitSlugTakenError:
        tournaments = await crud.list_all_tournaments(session)
        return templates.TemplateResponse(
            request=request,
            name="tournaments.html",
            context={"tournaments": tournaments, "refused": form},
            status_code=http.HTTPStatus.CONFLICT,
        )

    for sequence in range(1, form.rounds + 1):
        round_create = RoundCreate(
            tournament_id=tournament.id,
            sequence=sequence,
            name=f"Round {sequence}",
            abbreviation=None,
        )
        await round_crud.create_round(session, round_create)

    return RedirectResponse(
        request.url_for("tournament_page", slug=form.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@tournaments_router.get("/tournaments/{slug}")
async def tournament_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    current: CurrentRoundDep,
    session: SessionDep,
) -> Response:
    """Show how far a tournament has got, and what to do next."""
    team_count = await team_crud.count_teams(session, tournament.id)
    judges = await judge_crud.list_judges_in_tournament(session, tournament.id)
    rooms = await room_crud.list_rooms_in_tournament(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="tournament.html",
        context={
            "tournament": tournament,
            "team_count": team_count,
            "judge_count": len(judges),
            "room_count": len(rooms),
            "rounds": rounds,
            "current": current,
            "next_sequence": _next_sequence(rounds),
        },
    )


def _next_sequence(rounds: list[RoundDetails]) -> int:
    """Find the first gap that is after every drawn round."""
    taken = {round_.sequence for round_ in rounds}
    drawn = [round_.sequence for round_ in rounds if round_.progress.is_drawn]
    later = itertools.count(max(drawn, default=0) + 1)
    return next(sequence for sequence in later if sequence not in taken)
