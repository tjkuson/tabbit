from typing import Final

from fastapi import APIRouter
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import standings as crud
from tabbit.database.session import SessionDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

standings_router: Final = APIRouter(prefix="/tournaments/{slug}/standings")


@standings_router.get("")
async def standings_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    session: SessionDep,
) -> Response:
    """Rank every team using the ballots entered so far."""
    standings = await crud.get_standings(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="standings.html",
        context={
            "tournament": tournament,
            "standings": standings,
            "rounds": rounds,
        },
    )
