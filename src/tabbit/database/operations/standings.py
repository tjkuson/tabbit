from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from tabbit.database import models
from tabbit.database.session import read_transaction
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import Standing
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.debating.british_parliamentary import rank_teams


async def get_standings(
    session: AsyncSession,
    tournament_id: int,
) -> list[Standing] | None:
    """Work out the standings of a tournament from its ballots.

    Args:
        session: The database session to use for the operation.
        tournament_id: The ID of the tournament.

    Returns:
        The standings, None if the tournament was not found.
    """
    async with read_transaction(session):
        tournament_model = await session.get(models.Tournament, tournament_id)
        if tournament_model is None:
            return None

        debate_models = await session.scalars(
            select(models.Debate)
            .join(models.Round)
            .where(models.Round.tournament_id == tournament_id)
            .options(
                joinedload(models.Debate.teams).joinedload(models.DebateTeam.speeches),
            ),
        )
        team_ids = await session.scalars(
            select(models.Team.id).where(models.Team.tournament_id == tournament_id),
        )
        debates = [debate_model.to_domain() for debate_model in debate_models.unique()]

    decided = []
    for debate in debates:
        match debate:
            case DecidedDebate():
                decided.append(debate)
            case UndecidedDebate():
                pass
            case _:  # pragma: no cover
                assert_never(debate)
    return rank_teams(team_ids.all(), decided)
