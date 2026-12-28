from collections.abc import Collection
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.team import TeamCreate
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.team import TeamPatch
from tabbit.debating.teams import TeamKind
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitTeamNameTakenError(TabbitError):
    pass


@final
class TabbitTeamNotFoundError(TabbitError):
    pass


@final
class TabbitTeamsNotFoundError(TabbitError):
    def __init__(self, team_ids: Collection[int]) -> None:
        super().__init__(f"Teams {sorted(team_ids)} were not found.")
        self.team_ids = team_ids


@final
class TabbitTeamInDrawError(TabbitError):
    pass


@final
class TabbitTeamInBreakError(TabbitError):
    pass


async def create_team(
    session: AsyncSession,
    team_create: TeamCreate,
) -> Team:
    """Create a team.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitTeamNameTakenError: If another team in the tournament has the name.
        TabbitNoSeededRoundsError: If the team has a seeding group, and the tournament's
            format has no seeded rounds.
    """
    tournament_model = await session.get(models.Tournament, team_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_name_taken(session, team_create.tournament_id, team_create.name):
        raise TabbitTeamNameTakenError(f"The name {team_create.name} is taken.")
    tournament_model.format.rules.check_seeding_group(team_create.seeding_group)

    team_model = models.Team(
        name=team_create.name,
        abbreviation=team_create.abbreviation,
        kind=team_create.kind,
        seeding_group=team_create.seeding_group,
        tournament_id=team_create.tournament_id,
    )
    session.add(team_model)
    await session.flush()
    return team_model.to_schema()


async def get_team(
    session: AsyncSession,
    team_id: int,
) -> Team | None:
    team_model = await session.get(models.Team, team_id)
    if team_model is None:
        return None
    else:
        return team_model.to_schema()


async def delete_team(
    session: AsyncSession,
    team_id: int,
) -> int | None:
    """Delete a team.

    Raises:
        TabbitTeamInDrawError: If the team is in a debate.
        TabbitTeamInBreakError: If a break names the team.
    """
    is_in_draw = await session.scalars(
        select(exists().where(models.DebateTeam.team_id == team_id)),
    )
    if is_in_draw.one():
        raise TabbitTeamInDrawError
    if await is_in_break(session, team_id):
        raise TabbitTeamInBreakError

    return await session.scalar(
        delete(models.Team).where(models.Team.id == team_id).returning(models.Team.id),
    )


async def patch_team(
    session: AsyncSession,
    team_id: int,
    team_patch: TeamPatch,
) -> Team | None:
    """Patch a team.

    Raises:
        TabbitTeamNameTakenError: If another team in the tournament has the new name.
        TabbitTeamInBreakError: If a break names the team, and it would become a
            swing team.
        TabbitNoSeededRoundsError: If the team would have a seeding group, and the
            tournament's format has no seeded rounds.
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
    if team_patch.kind is not Unset:
        if team_patch.kind == TeamKind.SWING and await is_in_break(session, team_id):
            raise TabbitTeamInBreakError
        team_model.kind = team_patch.kind
    if team_patch.seeding_group is not Unset:
        tournament_model = await session.get_one(
            models.Tournament,
            team_model.tournament_id,
        )
        tournament_model.format.rules.check_seeding_group(team_patch.seeding_group)
        team_model.seeding_group = team_patch.seeding_group

    await session.flush()
    return team_model.to_schema()


async def list_teams(session: AsyncSession, tournament_id: int) -> list[Team]:
    """List a tournament's teams, in order of name."""
    team_models = await session.scalars(
        select(models.Team)
        .where(models.Team.tournament_id == tournament_id)
        .order_by(func.lower(models.Team.name)),
    )
    return [team_model.to_schema() for team_model in team_models]


async def check_teams(
    session: AsyncSession,
    tournament_id: int,
    team_ids: Collection[int],
) -> None:
    """Check that a tournament has these teams.

    Raises:
        TabbitTeamsNotFoundError: If it does not have one of them.
    """
    found_ids = await session.scalars(
        select(models.Team.id).where(
            models.Team.id.in_(team_ids),
            models.Team.tournament_id == tournament_id,
        ),
    )
    missing_ids = set(team_ids).difference(found_ids)
    if missing_ids != set():
        raise TabbitTeamsNotFoundError(missing_ids)


async def count_teams(
    session: AsyncSession,
    tournament_id: int,
) -> int:
    counts = await session.scalars(
        select(func.count()).where(models.Team.tournament_id == tournament_id),
    )
    return counts.one()


async def get_team_details(
    session: AsyncSession,
    team_id: int,
) -> TeamDetails | None:
    team_model = await session.get(
        models.Team,
        team_id,
        options=[
            selectinload(models.Team.speakers).selectinload(models.Speaker.tags),
        ],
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
        .options(selectinload(models.Team.speakers).selectinload(models.Speaker.tags)),
    )
    return [team_model.to_details() for team_model in team_models]


async def is_in_break(session: AsyncSession, team_id: int) -> bool:
    """Say whether a break names a team, even if the team does not break."""
    is_in_break = await session.scalars(
        select(
            or_(
                exists().where(models.BreakingTeam.team_id == team_id),
                exists().where(models.PassedOverTeam.team_id == team_id),
                exists().where(models.TiedTeam.team_id == team_id),
            ),
        ),
    )
    return is_in_break.one()


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Team.tournament_id == tournament_id,
                models.Team.name == name,
            ),
        ),
    )
    return is_taken.one()
