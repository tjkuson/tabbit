from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.schemas.standings import TeamStanding
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.debating.british_parliamentary import rank_teams


async def get_standings(
    session: AsyncSession,
    tournament_id: int,
) -> list[TeamStanding]:
    """Work out the standings of a tournament from its ballots.

    Args:
        session: The database session to use for the operation.
        tournament_id: The ID of the tournament.

    Returns:
        The teams from best to worst.
    """
    debate_models = await session.scalars(
        select(models.Debate)
        .join(models.Round)
        .where(models.Round.tournament_id == tournament_id)
        .options(
            selectinload(models.Debate.teams).selectinload(models.DebateTeam.speeches),
        ),
    )
    team_models = await session.scalars(
        select(models.Team).where(models.Team.tournament_id == tournament_id),
    )
    teams = {team_model.id: team_model.to_schema() for team_model in team_models}
    debates = [debate_model.to_domain() for debate_model in debate_models]

    decided = []
    for debate in debates:
        match debate:
            case DecidedDebate():
                decided.append(debate)
            case UndecidedDebate():
                pass
            case _:  # pragma: no cover
                assert_never(debate)

    return [
        TeamStanding(team=teams[standing.team_id], standing=standing)
        for standing in rank_teams(teams, decided)
    ]
