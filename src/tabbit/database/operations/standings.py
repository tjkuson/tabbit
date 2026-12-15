from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from tabbit.database import models
from tabbit.debating.british_parliamentary import Standing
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
    async with session.begin():
        # SQLite's driver only starts a transaction before a write. Without one, each
        # query could see different data.
        await session.execute(text("BEGIN"))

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

    return rank_teams(team_ids.all(), debates)
