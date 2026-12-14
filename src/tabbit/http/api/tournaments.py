import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import standings as standings_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.schemas import tournament as db_schemas
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitSlugTakenError
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.standings import Standing
from tabbit.http.api.schemas.tournament import ListTournamentsQuery
from tabbit.http.api.schemas.tournament import Slug
from tabbit.http.api.schemas.tournament import Tournament
from tabbit.http.api.schemas.tournament import TournamentCreate
from tabbit.http.api.schemas.tournament import TournamentID
from tabbit.http.api.schemas.tournament import TournamentPatch

logger = logging.getLogger(__name__)

tournaments_router: Final = APIRouter(
    prefix="/tournaments",
    tags=[Tags.TOURNAMENT],
)


@tournaments_router.post(
    "/create",
    responses=conflict_response("A tournament with this slug already exists"),
)
async def create_tournament(
    tournament: TournamentCreate,
    session: SessionDep,
) -> TournamentID:
    """Create a tournament."""
    db_tournament = db_schemas.TournamentCreate(**tournament.model_dump())
    try:
        tournament_id = await crud.create_tournament(session, db_tournament)
    except TabbitSlugTakenError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "A tournament with this slug already exists.",
        ) from exc

    logger.info("Created tournament.", extra={"tournament_id": tournament_id})
    return TournamentID(id=tournament_id)


@tournaments_router.get(
    "/by-slug/{slug}",
    responses=not_found_response("tournament"),
)
async def get_tournament_by_slug(
    slug: Slug,
    session: SessionDep,
) -> Tournament:
    """Get a tournament using its slug."""
    db_tournament = await crud.get_tournament_by_slug(session, slug)
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    logger.info("Got tournament by slug.", extra={"slug": slug})
    return Tournament.model_validate(db_tournament)


@tournaments_router.get(
    "/{tournament_id}",
    responses=not_found_response("tournament"),
)
async def get_tournament(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> Tournament:
    """Get a tournament using its ID."""
    db_tournament = await crud.get_tournament(session, tournament_id)
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    logger.info("Got tournament by ID.", extra={"tournament_id": tournament_id})
    return Tournament.model_validate(db_tournament)


@tournaments_router.delete(
    "/{tournament_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tournament"),
)
async def delete_tournament(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an existing tournament."""
    deleted_id = await crud.delete_tournament(session, tournament_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    logger.info("Deleted tournament by ID.", extra={"tournament_id": tournament_id})


@tournaments_router.patch(
    "/{tournament_id}",
    responses=not_found_response("tournament")
    | conflict_response("A tournament with this slug already exists"),
)
async def patch_tournament(
    tournament_id: PositiveInt64,
    tournament_patch: TournamentPatch,
    session: SessionDep,
) -> Tournament:
    """Patch an existing tournament."""
    patch_data = tournament_patch.model_dump()
    db_patch = db_schemas.TournamentPatch(**patch_data)
    try:
        db_tournament = await crud.patch_tournament(session, tournament_id, db_patch)
    except TabbitSlugTakenError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            "A tournament with this slug already exists.",
        ) from exc
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    logger.info(
        "Patched tournament.",
        extra={"tournament_patch": tournament_patch},
    )
    return Tournament.model_validate(db_tournament)


@tournaments_router.get(
    "/{tournament_id}/standings",
    responses=not_found_response("tournament"),
)
async def get_standings(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[Standing]:
    """Rank every team using the ballots saved so far.

    Ties on team points are broken by speaker points, then firsts, then seconds.
    """
    standings = await standings_crud.get_standings(session, tournament_id)
    if standings is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    logger.info("Got standings.", extra={"tournament_id": tournament_id})
    return [Standing.from_domain(standing) for standing in standings]


@tournaments_router.get("/")
async def list_tournaments(
    query: Annotated[ListTournamentsQuery, Query()],
    session: SessionDep,
) -> list[Tournament]:
    """List tournaments with optional filtering and pagination."""
    db_query = db_schemas.ListTournamentsQuery(**query.model_dump())
    db_tournaments = await crud.list_tournaments(session, db_query)
    logger.info("Listed tournaments.", extra={"query": query})
    return [
        Tournament.model_validate(db_tournament) for db_tournament in db_tournaments
    ]
