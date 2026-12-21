import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import team as crud
from tabbit.database.operations.team import TabbitTeamInDrawError
from tabbit.database.operations.team import TabbitTeamNameTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import team as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import TeamInDraw
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.team import ListTeamsQuery
from tabbit.http.api.schemas.team import Team
from tabbit.http.api.schemas.team import TeamCreate
from tabbit.http.api.schemas.team import TeamPatch

teams_router: Final = APIRouter(
    prefix="/teams",
    tags=[Tags.TEAM],
)


@teams_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        "A team with this name already exists in this tournament, "
        "or the tournament does not exist",
        NameTaken,
        TournamentNotFound,
    ),
)
async def create_team(
    request: Request,
    response: Response,
    team: TeamCreate,
    session: SessionDep,
) -> Team:
    """Create a team."""
    team_create = db_schemas.TeamCreate(
        tournament_id=team.tournament_id,
        name=team.name,
        abbreviation=team.abbreviation,
    )
    try:
        db_team = await crud.create_team(session, team_create)
    except TabbitTeamNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(request.url_for("get_team", team_id=db_team.id))
    return Team.model_validate(db_team)


@teams_router.get(
    "/{team_id}",
    responses=not_found_response("team"),
)
async def get_team(
    team_id: PositiveInt64,
    session: SessionDep,
) -> Team:
    """Get a team using its ID."""
    db_team = await crud.get_team(session, team_id)
    if db_team is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    return Team.model_validate(db_team)


@teams_router.delete(
    "/{team_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("team")
    | conflict_response("The team is in a draw", TeamInDraw),
)
async def delete_team(
    team_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a team that is not in a draw."""
    try:
        deleted_id = await crud.delete_team(session, team_id)
    except TabbitTeamInDrawError as exc:
        raise RefusalError(TeamInDraw()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")


@teams_router.patch(
    "/{team_id}",
    responses=not_found_response("team")
    | conflict_response(
        "A team with this name already exists in this tournament",
        NameTaken,
    ),
)
async def patch_team(
    team_id: PositiveInt64,
    team_patch: TeamPatch,
    session: SessionDep,
) -> Team:
    """Patch an existing team."""
    patch_data = team_patch.model_dump()
    db_patch = db_schemas.TeamPatch(**patch_data)
    try:
        db_team = await crud.patch_team(session, team_id, db_patch)
    except TabbitTeamNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    if db_team is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    return Team.model_validate(db_team)


@teams_router.get("")
async def list_teams(
    query: Annotated[ListTeamsQuery, Query()],
    session: SessionDep,
) -> list[Team]:
    """List teams with optional filtering and pagination."""
    db_query = db_schemas.ListTeamsQuery(**query.model_dump())
    db_teams = await crud.list_teams(session, db_query)
    return [Team.model_validate(db_team) for db_team in db_teams]
