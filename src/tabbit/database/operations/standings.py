from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.schemas.standings import TeamStanding
from tabbit.debating.british_parliamentary import DecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import UndecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import rank_teams
from tabbit.debating.rounds import RoundKind


async def get_standings(
    session: AsyncSession,
    tournament_id: int,
) -> list[TeamStanding]:
    """Work out a tournament's standings from its preliminary rounds, from the best."""
    debate_models = await session.scalars(
        select(models.Debate)
        .join(models.Round)
        .where(
            models.Round.tournament_id == tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
        )
        .options(
            selectinload(models.Debate.teams).selectinload(models.DebateTeam.speeches),
        ),
    )
    team_models = await session.scalars(
        select(models.Team).where(models.Team.tournament_id == tournament_id),
    )
    teams = {team_model.id: team_model.to_schema() for team_model in team_models}
    debates = [debate_model.to_preliminary() for debate_model in debate_models]

    decided = []
    for debate in debates:
        match debate:
            case DecidedPreliminaryDebate():
                decided.append(debate)
            case UndecidedPreliminaryDebate():
                pass
            case _:  # pragma: no cover
                assert_never(debate)

    return [
        TeamStanding(team=teams[standing.team_id], standing=standing)
        for standing in rank_teams(teams, decided)
    ]
