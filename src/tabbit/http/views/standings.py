import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import standings as crud
from tabbit.database.operations import tag as tag_crud
from tabbit.database.session import SessionDep
from tabbit.debating.rounds import RoundKind
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

standings_router: Final = APIRouter(prefix="/tournaments/{slug}")


@standings_router.get("/team-standings")
async def team_standings_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    session: SessionDep,
) -> Response:
    standings = await crud.list_team_standings(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="team_standings.html",
        context={
            "tournament": tournament,
            "standings": standings,
            "preliminary_rounds": [
                round_ for round_ in rounds if round_.kind == RoundKind.PRELIMINARY
            ],
        },
    )


@standings_router.get("/speaker-standings")
async def speaker_standings_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    session: SessionDep,
    tag_ids: Annotated[frozenset[PositiveInt64], Query()] = frozenset(),
) -> Response:
    tags = await tag_crud.list_tags_in_tournament(session, tournament.id)
    if not tag_ids.issubset(tag.id for tag in tags):
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    standings = await crud.list_speaker_standings(session, tournament.id, tag_ids)
    return templates.TemplateResponse(
        request=request,
        name="speaker_standings.html",
        context={
            "tournament": tournament,
            "standings": standings,
            "tags": tags,
            "ticked_tags": [tag for tag in tags if tag.id in tag_ids],
            "preliminary_rounds": [
                round_ for round_ in rounds if round_.kind == RoundKind.PRELIMINARY
            ],
        },
    )
