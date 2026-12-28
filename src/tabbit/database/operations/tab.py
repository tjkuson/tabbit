"""Loading a tournament's preliminary rounds, for the rules of its format to use."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.draw_schedule import get_draw_schedule
from tabbit.database.operations.formats import loading_results
from tabbit.debating.formats import Tab
from tabbit.debating.rounds import RoundKind


async def load_tab(session: AsyncSession, tournament_id: int) -> Tab:
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    schedule = await get_draw_schedule(session, tournament_id)
    team_models = await session.scalars(
        select(models.Team)
        .where(models.Team.tournament_id == tournament_id)
        .options(selectinload(models.Team.speakers)),
    )
    is_preliminary = (
        models.Round.tournament_id == tournament_id,
        models.Round.kind == RoundKind.PRELIMINARY,
    )
    round_models = await session.scalars(
        select(models.Round).where(*is_preliminary).order_by(models.Round.sequence),
    )
    rounds: dict[models.Round, list[models.Debate]] = {
        round_model: [] for round_model in round_models
    }
    debate_models = await session.scalars(
        select(models.Debate)
        .join(models.Debate.round)
        .where(*is_preliminary)
        .options(
            contains_eager(models.Debate.round),
            selectinload(models.Debate.teams).joinedload(models.DebateTeam.position),
            loading_results(),
        )
        .order_by(models.Debate.id),
    )
    for debate_model in debate_models:
        rounds[debate_model.round].append(debate_model)
    return tournament_model.to_tab(
        {team_model.id: team_model.to_entrant() for team_model in team_models},
        rounds,
        schedule,
    )
