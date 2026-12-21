from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.team import ListTeamsQuery
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.team import TeamCreate
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.team import TeamPatch
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitTeamNameTakenError(TabbitError):
    pass


@final
class TabbitTeamNotFoundError(TabbitError):
    pass


@final
class TabbitTeamInDrawError(TabbitError):
    pass


async def create_team(
    session: AsyncSession,
    team_create: TeamCreate,
) -> Team:
    """Create a team in the database.

    Args:
        session: The database session to use for the operation.
        team_create: The team creation data.

    Returns:
        The created team.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitTeamNameTakenError: If another team in the tournament has the name.
    """
    tournament_model = await session.get(models.Tournament, team_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_name_taken(session, team_create.tournament_id, team_create.name):
        raise TabbitTeamNameTakenError(f"The name {team_create.name} is taken.")

    team_model = models.Team(
        name=team_create.name,
        abbreviation=team_create.abbreviation,
        tournament_id=team_create.tournament_id,
    )
    session.add(team_model)
    await session.flush()
    return team_model.to_schema()


async def get_team(
    session: AsyncSession,
    team_id: int,
) -> Team | None:
    """Get a team via its ID.

    Args:
        session: The database session to use for the operation.
        team_id: The ID of the team to retrieve.

    Returns:
        The team if found, None otherwise.
    """
    team_model = await session.get(models.Team, team_id)
    if team_model is None:
        return None
    else:
        return team_model.to_schema()


async def delete_team(
    session: AsyncSession,
    team_id: int,
) -> int | None:
    """Delete a team via its ID.

    Args:
        session: The database session to use for the operation.
        team_id: The ID of the team to delete.

    Returns:
        The team ID if deleted, None if the team was not found.

    Raises:
        TabbitTeamInDrawError: If the team is in a debate.
    """
    is_in_draw = await session.scalars(
        select(exists().where(models.DebateTeam.team_id == team_id)),
    )
    if is_in_draw.one():
        raise TabbitTeamInDrawError

    return await session.scalar(
        delete(models.Team).where(models.Team.id == team_id).returning(models.Team.id),
    )


async def patch_team(
    session: AsyncSession,
    team_id: int,
    team_patch: TeamPatch,
) -> Team | None:
    """Patch a team.

    Args:
        session: The database session to use for the operation.
        team_id: The ID of the team to patch.
        team_patch: The partial team data to apply.

    Returns:
        The updated team, None if no team was found with the given ID.

    Raises:
        TabbitTeamNameTakenError: If another team in the tournament has the new name.
    """
    team_model = await session.get(models.Team, team_id)
    if team_model is None:
        return None

    if team_patch.name is not Unset and team_patch.name != team_model.name:
        if await _is_name_taken(session, team_model.tournament_id, team_patch.name):
            raise TabbitTeamNameTakenError(f"The name {team_patch.name} is taken.")
        team_model.name = team_patch.name
    if team_patch.abbreviation is not Unset:
        team_model.abbreviation = team_patch.abbreviation

    await session.flush()
    return team_model.to_schema()


async def list_teams(
    session: AsyncSession,
    list_teams_query: ListTeamsQuery,
) -> list[Team]:
    """List teams with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_teams_query: The query parameters.

    Returns:
        The list of teams matching the criteria.
    """
    query = (
        select(models.Team)
        .order_by(models.Team.id)
        .offset(list_teams_query.offset)
        .limit(list_teams_query.limit)
    )
    if list_teams_query.name is not None:
        query = query.filter(
            models.Team.name.icontains(list_teams_query.name, autoescape=True)
        )
    if list_teams_query.tournament_id is not None:
        query = query.filter(
            models.Team.tournament_id == list_teams_query.tournament_id
        )

    result = await session.execute(query)
    teams = result.scalars().all()
    return [team.to_schema() for team in teams]


async def count_teams(
    session: AsyncSession,
    tournament_id: int,
) -> int:
    """Count the teams in a tournament."""
    counts = await session.scalars(
        select(func.count()).where(models.Team.tournament_id == tournament_id),
    )
    return counts.one()


async def get_team_details(
    session: AsyncSession,
    team_id: int,
) -> TeamDetails | None:
    """Get a team and its speakers."""
    team_model = await session.get(
        models.Team,
        team_id,
        options=[selectinload(models.Team.speakers)],
    )
    if team_model is None:
        return None

    return team_model.to_details()


async def list_team_details(
    session: AsyncSession,
    tournament_id: int,
) -> list[TeamDetails]:
    """List a tournament's teams and their speakers, in order of team name."""
    team_models = await session.scalars(
        select(models.Team)
        .where(models.Team.tournament_id == tournament_id)
        .order_by(func.lower(models.Team.name))
        .options(selectinload(models.Team.speakers)),
    )
    return [team_model.to_details() for team_model in team_models]


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    """Say whether a team in the tournament has this name."""
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Team.tournament_id == tournament_id,
                models.Team.name == name,
            ),
        ),
    )
    return is_taken.one()
